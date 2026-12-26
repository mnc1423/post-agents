"""Select question-specific evidence from a complete conversation graph."""
from conversation_graph import COMMON_WORDS, merge_facts
from knowledge_graph import name_key
from strategy_builder import blocks, scored, search, terms, tokens, validate_history, verbatim

AUTO_CUTOFF = .35
MIN_COVERAGE = .5
STOP = COMMON_WORDS | set("what when where who why which how do does did can could would "
                          "should me tell about please much many now currently".split())
PAST = set("original originally earlier previous previously before old first initially former "
           "past changed change changes replaced instead used 이전 처음 변경 원래 과거 예전 바뀌".split())
TAIL = dict(low=4, medium=2, high=1, auto=2, custom=0)


def render(facts, quotes, passages, tail):
    lines, seen = [], set()
    for f in sorted(facts, key=lambda f: f["turn"]):
        subject, value, quote = f["subject"], f["object"], f["quote"]
        line = f"{subject} {f['relation'].replace('_', ' ')} {value} [t{f['turn']}]"
        if quotes and quote not in seen and not any(quote in p for _, p in passages):
            seen.add(quote)
            if all(name_key(x) in name_key(quote) for x in (subject, value)):
                line = f'"{quote}" [t{f["turn"]}]'
            else:
                line += f' — "{quote}"'
        if "superseded_by" in f:
            line += " (later replaced)"
        lines.append(line)
    sections = []
    if lines:
        sections.append("Facts:\n" + "\n".join(lines))
    if passages:
        sections.append("Original passages:\n" + "\n".join(line for _, line in passages))
    if tail:
        sections.append("Recent conversation:\n" + tail)
    return "\n\n".join(sections)


def entities(f):
    return {name_key(f["subject"]), name_key(f["object"])}


def ranked(rows, query, level):
    def priority(f):
        return -f["score"], -f["turn"]

    hits = sorted(scored(rows, query), key=priority)
    if not hits:
        return []
    if level in ("medium", "auto"):
        seeds = hits[:3]
        matched = {f["text"] for f in hits}
        for f in rows:
            if "superseded_by" in f or f["text"] in matched:
                continue
            for seed in seeds:
                if entities(f) & entities(seed):
                    hits.append(dict(f, score=seed["score"]/2))
                    break
        hits.sort(key=priority)

    # Reserve space for matching replacements before a stronger historical hit.
    current = {}
    for f in hits:
        if "superseded_by" not in f:
            current.setdefault((name_key(f["subject"]), f["relation"]), []).append(f)
    chosen = {}
    for f in hits:
        if level == "auto" and f["score"] < hits[0]["score"]*AUTO_CUTOFF:
            break
        key = name_key(f["subject"]), f["relation"]
        if "superseded_by" in f:
            for replacement in current.pop(key, []):
                chosen[replacement["text"]] = replacement
        chosen[f["text"]] = f
        if level == "high" and len(chosen) >= 8:
            break
    result = list(chosen.values())
    return result[:8] if level == "high" else result


def select(history, facts, question, level, *, limit=None, quotes=True, recent=None):
    validate_history(history)
    if not isinstance(level, str) or level not in TAIL:
        raise ValueError("Choose a graph compression level.")
    if not isinstance(question, str) or (level != "low" and not question.strip()):
        raise ValueError("Enter a question for graph compression.")
    if limit is not None and (type(limit) != int or limit < 1):
        raise ValueError("Choose a positive whole token limit.")
    if type(quotes) != bool or (recent is not None and (type(recent) != int or not 0 <= recent <= 50)):
        raise ValueError("Choose a boolean for quotes and 0–50 recent turns.")
    if level == "custom" and limit is None:
        raise ValueError("Custom requires a token limit.")
    facts = merge_facts(facts)["facts"]
    if any(f["turn"] > len(history) for f in facts):
        raise ValueError("Fact turn outside selected history.")
    count = recent if level == "custom" and recent is not None else TAIL[level]
    split = max(0, len(history)-count)
    original = blocks(dict(history=history))
    tail = verbatim([b for b in original if b["turn"] > split])
    if limit and tokens(render([], False, [], tail)) > limit:
        raise ValueError("Recent turns do not fit the token limit.")
    words = set(terms(question))
    query = words - STOP
    past = level != "low" and bool(words & PAST)
    rows = [dict(f, text=" ".join((f["subject"], f["relation"].replace("_", " "),
                                   f["object"], f["quote"])))
            for f in facts if f["turn"] <= split and (past or "superseded_by" not in f)]
    chosen = rows if level == "low" else ranked(rows, query, level)
    passages = []
    reason = level
    if level == "auto" and split:
        covered = query.intersection(terms(" ".join(f["text"] for f in chosen)))
        if not chosen or len(covered) < MIN_COVERAGE*len(query):
            reason = "weak evidence"
            for b in search(dict(history=history[:split]), question):
                line = f'[t{b["turn"]}] {b["speaker"].title()}: {b["text"]}'
                if tokens(render([], False, passages + [(b["turn"], line)], "")) <= 600:
                    passages.append((b["turn"], line))

    show = quotes if level == "custom" else level != "high"
    context = render(chosen, show, passages, tail)
    while passages and limit and tokens(context) > limit:
        passages.pop()
        context = render(chosen, show, passages, tail)
    if limit and tokens(context) > limit:
        # Find the longest ranked prefix that fits, including headers and separators.
        lo, hi = 0, len(chosen)
        while lo+1 < hi:
            mid = (lo+hi)//2
            if tokens(render(chosen[:mid], show, [], tail)) <= limit:
                lo = mid
            else:
                hi = mid
        chosen = chosen[:lo]
        context = render(chosen, show, [], tail)
    return dict(context=context, tokens=tokens(context), before=tokens(verbatim(original)),
                kept_facts=len(chosen), total_facts=len(facts), recent_turns=len(history)-split,
                archive_turns=list(dict.fromkeys(turn for turn, _ in passages)),
                reason=reason)
