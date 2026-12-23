"""Build a source-backed knowledge graph from structured facts or short documents."""

import argparse
import json
from pathlib import Path

import llm
from evaluation import source_quote, structured


RELATIONS = {
    "owned_by": ("service", "team"),
    "depends_on": ("product", "service"),
}
MAX_PROSE_CHARS = 12_000


def extract(text, options):
    if not text.strip() or len(text) > MAX_PROSE_CHARS:
        raise ValueError(f"Prose must contain 1–{MAX_PROSE_CHARS:,} characters of text.")
    return structured(
        options, {"source": text, "relations": RELATIONS},
        "Extract only explicitly stated current relationships matching the supplied relation types. "
        "Do not infer facts, resolve aliases, or extract negated, proposed, uncertain or historical "
        "relationships. Use names as written in the source. Return an array of objects with "
        'string fields "subject", "relation", "object", and "quote". The quote must be an exact '
        "source passage supporting the whole relationship. Return [] if none apply.",
    )


def build_graph(sources, *, options=None):
    """Build a snapshot; each source is (name, text, is_structured)."""
    nodes = {}
    edges = {}
    owners = {}
    skipped = []

    def node(kind, name):
        key = kind, name.casefold()
        if key not in nodes:
            nodes[key] = dict(id=len(nodes) + 1, type=kind, name=name)
        return nodes[key]["id"]

    for source, text, is_structured in sources:
        try:
            if is_structured:
                facts = json.loads(text)
            else:
                if options is None:
                    raise ValueError("Select a model to import prose.")
                facts = extract(text, options)
            if not isinstance(facts, list):
                raise ValueError("Expected an array of relationship objects.")
            fields = ("subject", "relation", "object") if is_structured else (
                "subject", "relation", "object", "quote"
            )
            skipped_before = len(skipped)
            for index, fact in enumerate(facts, 1):
                if not isinstance(fact, dict) or not all(
                    isinstance(fact.get(field), str) and fact[field].strip() for field in fields
                ):
                    if is_structured:
                        raise ValueError(f"Relationship {index} requires nonempty {', '.join(fields)}.")
                    skipped.append(dict(source=source, record=index, reason="missing relationship field"))
                    continue
                subject, relation, object_name = (" ".join(fact[field].split()) for field in fields[:3])
                if relation not in RELATIONS:
                    if is_structured:
                        raise ValueError(f"Relationship {index} uses an unsupported relation.")
                    skipped.append(dict(source=source, record=index, reason="unsupported relation"))
                    continue
                evidence = {"source": source}
                if is_structured:
                    evidence["record"] = index
                else:
                    quote = source_quote(text, fact["quote"])
                    if quote is None:
                        skipped.append(dict(source=source, record=index, reason="unsupported quote"))
                        continue
                    evidence["quote"] = quote
                subject_type, object_type = RELATIONS[relation]
                key = node(subject_type, subject), relation, node(object_type, object_name)
                if relation == "owned_by":
                    owners.setdefault(key[0], set()).add(key[2])
                edge = edges.setdefault(key, dict(subject=key[0], relation=relation,
                                                  object=key[2], evidence=[]))
                if evidence not in edge["evidence"]:
                    edge["evidence"].append(evidence)
            if not is_structured and facts and len(skipped) - skipped_before == len(facts):
                raise ValueError("No valid relationships returned. Retry extraction.")
        except ValueError as error:
            raise ValueError(f"{source}: {error}") from error

    conflicts = [dict(subject=subject, relation="owned_by", objects=sorted(teams))
                 for subject, teams in owners.items() if len(teams) > 1]
    return dict(nodes=list(nodes.values()), relationships=list(edges.values()),
                conflicts=conflicts, skipped=skipped)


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
