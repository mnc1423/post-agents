"""Extract explicit user facts from prior turns, newest value per key."""
import json
import re

FIELD = re.compile(r"([\w][\w .-]{0,63})\s*[:=]\s*(.{1,500})")


def select(history, *, max_bytes, recent=0, cite_turns=False):
    facts = {}
    for index, turn in enumerate(history):
        for line in turn["user"].splitlines():
            match = FIELD.fullmatch(line.strip())
            if match:
                key = match[1].strip().casefold()
                facts.pop(key, None)
                if index < len(history) - recent:
                    facts[key] = match[2].strip() + (f" [turn {index + 1}]" if cite_turns else "")
    if max_bytes is None:
        return json.dumps(facts, ensure_ascii=False) if facts else "", len(facts)
    chosen = {}
    remaining = max_bytes - 2
    for key, value in reversed(facts.items()):
        cost = len(json.dumps({key:value}, ensure_ascii=False).encode()) - 2 + (2 if chosen else 0)
        if cost <= remaining:
            chosen[key] = value
            remaining -= cost
    return json.dumps(chosen, ensure_ascii=False) if chosen else "", len(chosen)
