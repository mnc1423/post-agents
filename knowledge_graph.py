"""Build a source-backed knowledge graph from structured facts or short documents."""

import argparse
import json
import re
from pathlib import Path

import llm
from evaluation import source_quote, structured


RELATIONS = {
    "owned_by": ("service", "team"),
    "depends_on": ("product", "service"),
}
ALIAS_RELATION = "alias_of"
MAX_PROSE_CHARS = 12_000
NAME_SEPARATOR = re.compile(r"[\s_-]+")
KOREAN_PARTICLE = r"(?:은|는|이|가|을|를|의|에|에서|에게|께|와|과|도|만|로|으로|부터|까지|하고|랑|이랑)?"


def name_key(name):
    return NAME_SEPARATOR.sub(" ", name.casefold()).strip()


def quote_mentions(quote, names):
    # Korean particles attach directly to names in any script, as in "Atlas는".
    return any(name and re.search(r"(?<!\w)" + re.escape(name) + KOREAN_PARTICLE + r"(?!\w)", quote)
               for name in names)


def extract(text, options):
    if not text.strip() or len(text) > MAX_PROSE_CHARS:
        raise ValueError(f"Prose must contain 1–{MAX_PROSE_CHARS:,} characters of text.")
    return structured(
        options, {"source": text, "relations": {
            **RELATIONS, "depends_on": ("product or service", "service"),
        }},
        "Extract only explicitly stated current relationships matching the supplied relation types. "
        "Do not infer facts, resolve aliases, or extract negated, proposed, uncertain or historical "
        "relationships. Use names as written in the source. Return an array of objects with "
        'string fields "subject", "relation", "object", and "quote". The quote must be an exact '
        "source passage containing both names and supporting the whole relationship. "
        "Return [] if none apply.",
    )


def build_graph(sources, *, options=None):
    """Build a snapshot; each source is (name, text, is_structured)."""
    aliases = {}
    canonical_names = {}
    batches = []
    for source, text, is_structured in sources:
        try:
            if not is_structured and options is None:
                raise ValueError("Select a model to import prose.")
            facts = json.loads(text) if is_structured else extract(text, options)
            if not isinstance(facts, list):
                raise ValueError("Expected an array of relationship objects.")
            batch = []
            for index, fact in enumerate(facts, 1):
                fields = relationship_fields(fact, prose=not is_structured)
                if fields is None:
                    if is_structured:
                        raise ValueError(f"Relationship {index} requires nonempty subject, relation, object.")
                elif is_structured:
                    subject, relation, object_name = fields
                    if relation == ALIAS_RELATION:
                        alias, target = name_key(subject), name_key(object_name)
                        if alias == target:
                            raise ValueError(f"Relationship {index} declares a self-alias.")
                        if alias in aliases and aliases[alias] != target:
                            raise ValueError(
                                f"Relationship {index} has contradictory alias targets for {subject!r}."
                            )
                        aliases[alias] = target
                        canonical_names.setdefault(target, object_name)
                        continue
                    if relation not in RELATIONS:
                        raise ValueError(f"Relationship {index} uses an unsupported relation.")
                batch.append((index, fields, fact))
            batches.append((source, text, is_structured, batch))
        except ValueError as error:
            raise ValueError(f"{source}: {error}") from error

    resolved = {}
    names = {}
    for alias in aliases:
        path = {}
        target = alias
        while target in aliases and target not in resolved:
            if target in path:
                cycle = " -> ".join([*path, target])
                raise ValueError(f"Alias cycle: {cycle}.")
            path[target] = None
            target = aliases[target]
        target = resolved.get(target, target)
        for name in path:
            resolved[name] = target
            names.setdefault(target, {target}).add(name)

    records = []
    skipped = []
    services = set()
    for source, text, is_structured, batch in batches:
        accepted_before = len(records)
        for index, fields, fact in batch:
            if fields is None:
                skipped.append(dict(source=source, record=index, reason="missing relationship field"))
                continue
            subject, relation, object_name = fields
            subject_key = name_key(subject)
            object_key = name_key(object_name)
            subject_key = resolved.get(subject_key, subject_key)
            object_key = resolved.get(object_key, object_key)
            if is_structured:
                if subject_key == object_key:
                    raise ValueError(f"{source}: Relationship {index}: self relationship.")
                evidence = dict(source=source, record=index)
            else:
                quote, reason = prose_evidence(text, fact, relation, subject_key, object_key, names)
                if reason:
                    skipped.append(dict(source=source, record=index, reason=reason))
                    continue
                evidence = dict(source=source, quote=quote)
            records.append((subject_key, subject, relation, object_key, object_name, evidence))
            services.add(subject_key if relation == "owned_by" else object_key)
        if not is_structured and batch and len(records) == accepted_before:
            raise ValueError(f"{source}: No valid relationships returned. Retry extraction.")

    nodes = {}
    edges = {}
    owners = {}

    def node(kind, name_key, name):
        key = kind, name_key
        if key not in nodes:
            nodes[key] = dict(id=len(nodes) + 1, type=kind, name=canonical_names.get(name_key, name))
        return nodes[key]["id"]

    for subject_key, subject, relation, object_key, object_name, evidence in records:
        subject_type, object_type = RELATIONS[relation]
        if relation == "depends_on" and subject_key in services:
            subject_type = "service"
        key = node(subject_type, subject_key, subject), relation, node(object_type, object_key, object_name)
        if relation == "owned_by":
            owners.setdefault(key[0], set()).add(key[2])
        edge = edges.setdefault(key, dict(subject=key[0], relation=relation,
                                          object=key[2], evidence=[]))
        if evidence not in edge["evidence"]:
            edge["evidence"].append(evidence)

    conflicts = [dict(subject=subject, relation="owned_by", objects=sorted(teams))
                 for subject, teams in owners.items() if len(teams) > 1]
    return dict(nodes=list(nodes.values()), relationships=list(edges.values()),
                conflicts=conflicts, skipped=skipped)


def relationship_fields(fact, *, prose):
    fields = ("subject", "relation", "object", "quote") if prose else ("subject", "relation", "object")
    if isinstance(fact, dict) and all(
        isinstance(fact.get(field), str) and fact[field].strip() for field in fields
    ):
        return tuple(fact[field].strip() for field in fields[:3])


def prose_evidence(text, fact, relation, subject, object_name, names):
    if relation not in RELATIONS:
        return None, "unsupported relation"
    if subject == object_name:
        return None, "self relationship"
    quote = source_quote(text, fact["quote"])
    if quote is None:
        return None, "unsupported quote"
    normalized = name_key(quote)
    if not all(quote_mentions(normalized, names.get(name, (name,))) for name in (subject, object_name)):
        return None, "names not in quote"
    return quote, None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=Path, help="JSON facts, or .txt/.md prose")
    parser.add_argument("--provider", choices=llm.BASES, default="local")
    parser.add_argument("--model", help="Model ID required for prose")
    args = parser.parse_args()
    try:
        sources = []
        for path in args.sources:
            suffix = path.suffix.lower()
            if suffix not in {".json", ".txt", ".md"}:
                raise ValueError(f"{path}: expected .json, .txt or .md.")
            with path.open(encoding="utf-8", newline="") as file:
                sources.append((str(path), file.read(), suffix == ".json"))
        options = dict(provider=args.provider, model=args.model) if args.model else None
        graph = build_graph(sources, options=options)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(graph, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
