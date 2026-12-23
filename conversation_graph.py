"""Extract and merge source-backed facts from paired conversation turns."""

import re

from evaluation import source_quote, structured
from knowledge_graph import name_key, quote_mentions, relationship_fields
from preprocessing.dictionary_summary.agent import FIELD


MAX_TURN_CHARS = 12_000
SPEAKERS = ("user", "assistant")
RELATIONS = {
    "is": "named property or topic to its value (number, price, limit, format, name or status)",
    "scheduled_for": "event to date or time",
    "located_at": "event or thing to place",
    "responsible_for": "person or team to duty or thing",
    "includes": "whole to part",
    "requires": "activity or thing to requirement",
    "not_allowed": "person or thing to what is forbidden",
    "replaced_by": "old item to new item",
    "because": "decision or change to reason",
}
SINGLE_VALUED = {"is", "scheduled_for", "located_at"}
COMMON_WORDS = set("a an the and or of to for in on at by with as is are was were be it its "
                   "this that they their we our you your from has have had will".split())
# Keep the examples unrelated to the bundled demos, which are used for evaluation.
INSTRUCTION = (
    'Extract confirmed facts as a compact JSON array of {"subject","relation","object","quote"} '
    "objects with string values. Use the suggested relations or another short relation "
    "(1–4 words, up to 40 characters). Use the specific event or thing the value belongs to, "
    'such as "boiler inspection", rather than the overall project or "it". Keep the subject '
    "consistent when a value changes. Keep multiple formats or other values confirmed together in "
    "one object. Copy values exactly and use the source language. Include confirmed earlier values, "
    "corrections, final decisions, reasons, permissions and prohibitions. Exclude pure suggestions, "
    "questions and pleasantries. Use a short exact quote from one message that supports the value. "
    'Be compact: output space is limited. Example: [{"subject":"boiler inspection",'
    '"relation":"scheduled_for","object":"Tuesday","quote":"The inspection is Tuesday."}]. '
    "Return [] if there are no facts."
)


def relation_key(relation):
    normalized = name_key(relation)
    if len(normalized) <= 40 and 1 <= len(normalized.split()) <= 4:
        return normalized.replace(" ", "_")


def significant_words(value):
    words = set(re.findall(r"[^\W_]+(?:\.\d+)*", name_key(value)))
    return (words - COMMON_WORDS) or words


def extract_turns(turns, first_turn, options):
    if type(first_turn) is not int or first_turn < 1:
        raise ValueError("first_turn must be a positive integer.")
    if not isinstance(turns, list) or not turns or any(
        not isinstance(turn, dict) or any(not isinstance(turn.get(speaker), str) for speaker in SPEAKERS)
        for turn in turns
    ):
        raise ValueError("Choose a nonempty list of turns with user and assistant text.")
    messages = [(number, speaker, turn[speaker])
                for number, turn in enumerate(turns, first_turn) for speaker in SPEAKERS]
    if sum(len(message) for _, _, message in messages) > MAX_TURN_CHARS:
        raise ValueError(f"Turn text must total at most {MAX_TURN_CHARS:,} characters.")
    items = structured(options, {
        "suggested_relations": RELATIONS,
        "turns": [{speaker: turn[speaker] for speaker in SPEAKERS} for turn in turns],
    }, INSTRUCTION)
    if not isinstance(items, list):
        raise ValueError("Expected an array of conversation facts.")

    source = " ".join(name_key(message) for _, _, message in messages)
    facts, skipped = [], []
    explicit = set()
    for turn, speaker, message in messages:
        if speaker == "user":
            for line in message.splitlines():
                quote = line.strip()
                match = FIELD.fullmatch(quote)
                if match and match[2].strip():
                    subject, value = match[1].strip(), match[2].strip()
                    facts.append(dict(subject=subject, relation="is", object=value,
                                      quote=quote, turn=turn, speaker=speaker))
                    explicit.add((turn, name_key(subject), "is", name_key(value)))
    for record, item in enumerate(items, 1):
        fields = relationship_fields(item, prose=True)
        if fields is None:
            reason = "missing fact field"
        else:
            subject, relation, value = fields
            relation = relation_key(relation)
            if relation is None:
                reason = "unsupported relation"
            else:
                for turn, speaker, message in reversed(messages):
                    quote = source_quote(message, item["quote"])
                    if quote is not None:
                        break
                else:
                    quote = None
                if quote is None:
                    reason = "unsupported quote"
                elif not quote_mentions(source, significant_words(subject)):
                    reason = "subject not in turns"
                else:
                    words = significant_words(value)
                    normalized = name_key(quote)
                    matches = sum(quote_mentions(normalized, (word,)) for word in words)
                    required = (len(words) + 1) // 2 if relation == "because" else len(words)
                    if words and matches >= required:
                        if (turn, name_key(subject), relation, name_key(value)) not in explicit:
                            facts.append(dict(subject=subject, relation=relation, object=value,
                                              quote=quote, turn=turn, speaker=speaker))
                        continue
                    reason = "object not supported by quote"
        skipped.append(dict(record=record, reason=reason))
    return dict(facts=facts, skipped=skipped)


def merge_facts(facts):
    if not isinstance(facts, list):
        raise ValueError("Expected an array of conversation facts.")
    unique = {}
    for record, fact in enumerate(facts, 1):
        fields = relationship_fields(fact, prose=True)
        if (fields is None or relation_key(fields[1]) is None
                or type(fact.get("turn")) is not int or fact["turn"] < 1
                or fact.get("speaker") not in SPEAKERS):
            raise ValueError(f"Invalid conversation fact at record {record}.")
        subject, relation, value = fields
        key = name_key(subject), relation_key(relation), name_key(value)
        if not key[0] or not key[2]:
            raise ValueError(f"Invalid conversation fact at record {record}.")
        quote, turn, speaker = fact["quote"].strip(), fact["turn"], fact["speaker"]
        # Resolve equal-turn duplicates independently of the order of the batches.
        candidate = turn, subject, value, speaker, quote
        if key not in unique or candidate > unique[key]:
            unique[key] = candidate

    latest = {}
    for (subject, relation, _), candidate in unique.items():
        turn = candidate[0]
        key = subject, relation
        latest[key] = max(turn, latest.get(key, turn))

    merged = []
    for (subject_key, relation, _), (turn, subject, value, speaker, quote) in sorted(
        unique.items(), key=lambda item: (-item[1][0], item[0])
    ):
        fact = dict(subject=subject, relation=relation, object=value, quote=quote,
                    turn=turn, speaker=speaker)
        newest = latest[subject_key, relation]
        if relation in SINGLE_VALUED and turn < newest:
            fact["superseded_by"] = newest
        merged.append(fact)

    return dict(facts=merged, text=render_evidence(merged))


def render_evidence(facts):
    evidence, subjects = {}, {}
    for fact in facts:
        subject = " ".join(fact["subject"].split())
        subject_key = name_key(subject)
        subjects.setdefault(subject_key, subject)
        quote = " ".join(fact["quote"].split())
        key = fact["turn"], quote
        current, earlier = evidence.setdefault(key, ({}, {}))
        labels = earlier if "superseded_by" in fact else current
        labels[subject_key] = None

    groups = {}
    order = {subject: index for index, subject in enumerate(subjects)}
    for (turn, quote), (current, earlier) in evidence.items():
        labels = tuple(sorted(current or earlier, key=order.get)[:3])
        groups.setdefault(labels, []).append((not current, turn, quote))

    lines = ["Evidence extracted from the conversation. [tN] marks the turn. "
             "Later values win where evidence is marked earlier."]
    for labels, quotes in sorted(groups.items(), key=lambda item: order[item[0][0]]):
        passages = []
        quotes.sort(key=lambda entry: entry[0])
        for earlier, turn, quote in quotes:
            passages.append(f'{"earlier: " if earlier else ""}{quote} [t{turn}]')
        first_quote = name_key(quotes[0][2])
        label = " / ".join(subjects[key] for key in labels)
        if len(labels) == 1 and re.match(re.escape(labels[0]) + r"(?!\w)", first_quote):
            lines.append(" | ".join(passages))
        else:
            lines.append(f"{label}: " + " | ".join(passages))
    return "\n".join(lines)
