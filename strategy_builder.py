"""Plan and assemble memory from numbered source passages."""
import math
import re
from collections import Counter
from json import JSONDecodeError
from itertools import groupby, chain

import evaluation
from preprocessing.reduced_history.agent import reduce, SOCIAL, CHANGE, BOUNDARY

LAYERS = (["recent"], ["graph"], ["reduced"], ["graph", "reduced"], ["archive"])
SIGNAL = re.compile(r"\d+(?:[./:-]\d+)*|\w+:[ \t]*\S+|\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)


def tokens(text):
    return (len(text.encode()) + 3)//4


def validate_history(history):
    if not isinstance(history, list) or not 1 <= len(history) <= 500 or any(
        not isinstance(t, dict) or not all(isinstance(t.get(k), str) for k in ("user", "assistant"))
        for t in history
    ):
        raise ValueError("Choose 1–500 complete turns.")
    return history


def blocks(source):
    if not isinstance(source, dict) or len(source) != 1:
        raise ValueError("Choose exactly one conversation or document.")
    rows = []
    if "history" in source:
        messages = [(i, role, turn[role]) for i, turn in enumerate(validate_history(source["history"]), 1)
                    for role in ("user", "assistant")]
    elif isinstance(source.get("text"), str) and source["text"]:
        messages = [(None, None, source["text"])]
    else:
        raise ValueError("Enter a document or choose a conversation.")
    for turn, speaker, message in messages:
        # Keep separators on the preceding paragraph.
        start = offset = 0
        fence = None
        blank = False
        ends = []
        for line in message.splitlines(True):
            stripped = line.strip()
            if not fence and stripped and blank:
                ends.append(offset)
            blank = not stripped and not fence
            if fence:
                if stripped.startswith(fence):
                    fence = None
            elif stripped.startswith(('```', '~~~')):
                fence = stripped[:3]
            offset += len(line)
        for end in ends + [len(message)]:
            paragraph = message[start:end]
            rows_start = start
            if len(paragraph) > 2000 and not re.search(r"(?m)^[ \t]*(?:```|~~~)", paragraph):
                last = start
                for point in chain((start+m.end() for m in BOUNDARY.finditer(paragraph)), [end]):
                    if point - rows_start > 2000 and last > rows_start:
                        rows.append(dict(id=len(rows)+1, turn=turn, speaker=speaker, text=message[rows_start:last]))
                        rows_start = last
                    last = point
            rows.append(dict(id=len(rows)+1, turn=turn, speaker=speaker, text=message[rows_start:end]))
            start = end
    return rows


def valid_layers(value):
    return value in LAYERS or value == ["reduced", "graph"]


def validate_parts(parts, count):
    if type(count) != int or count < 1 or not isinstance(parts, list) or not parts:
        raise ValueError("Provide a list of parts.")
    first = 1
    for i, p in enumerate(parts, 1):
        if (not isinstance(p, dict) or type(p.get("from")) != int or type(p.get("to")) != int
                or p["from"] != first or not first <= p["to"] <= count):
            raise ValueError(f"Part {i} must start at block {first} and end by {count}.")
        if not valid_layers(p.get("layers")):
            raise ValueError(f"Invalid layers in part {i}.")
        if not isinstance(p.get("title"), str) or not isinstance(p.get("why", ""), str):
            raise ValueError(f"Check title and reason in part {i}.")
        first = p["to"] + 1
    if first != count + 1:
        raise ValueError(f"Cover every block through {count}.")


def check_budget(budget):
    if type(budget) != int or budget < 1:
        raise ValueError("Use a positive integer token budget.")


def signal(sentence):
    return len(SIGNAL.findall(sentence)) + 2*len(CHANGE.findall(sentence.casefold()))


def title(rows):
    sentences = [s.strip() for b in rows for s in BOUNDARY.split(b["text"]) if s.strip()]
    best = max(sentences, key=lambda s: (signal(s), len(set(s.split()))), default="Empty")
    return " ".join(best.split()[:8])[:80]


def rules(rows, recent):
    parts = list(sections(rows, recent))
    # Send only the denser half of a fact-heavy source to the graph.
    density = [signal("\n".join(b["text"] for b in rows[p["from"]-rows[0]["id"]:p["to"]-rows[0]["id"]+1]))
               / max(1, p.pop("size")) for p in parts]
    dense = sorted(d for d, p in zip(density, parts) if "graph" in p["layers"])
    for d, p in zip(density, parts):
        if "graph" in p["layers"] and d < dense[len(dense)//2]:
            p.update(layers=["reduced"], why="Fewer values than other parts.")
    return parts


def sections(rows, recent):
    start = size = 0
    for i, b in enumerate(rows):
        cost = tokens(b["text"])
        boundary = i > start and b["turn"] != rows[i-1]["turn"]
        latest = recent and b["turn"] == recent
        if i > start and (boundary and (size >= 300 or latest) or not latest and size+cost > 800):
            yield classify(rows[start:i], recent)
            start, size = i, 0
        size += cost
    yield classify(rows[start:], recent)


def classify(rows, recent):
    text = "\n".join(b["text"] for b in rows)
    if recent and rows[0]["turn"] == recent:
        layers, why = ["recent"], "Latest turn fits."
    elif all(SOCIAL.fullmatch(b["text"].strip()) for b in rows):
        layers, why = ["archive"], "Pleasantries."
    elif signal(text) >= max(2, tokens(text)/100):
        layers, why = ["graph", "reduced"], "Frequent values or corrections."
    else:
        layers, why = ["reduced"], "Keep informative sentences."
    return {"from": rows[0]["id"], "to": rows[-1]["id"], "title": title(rows), "layers": layers, "why": why,
            "size": tokens(text)}


def chunks(rows):
    batch = []
    size = 0
    for _, group in groupby(rows, lambda b: b["turn"] or -b["id"]):
        turn = list(group)
        if batch and size + sum(tokens(b["text"]) for b in turn) > 6000:
            yield batch
            batch, size = [], 0
        for b in turn:
            cost = tokens(b["text"])
            if batch and size + cost > 6000:
                yield batch
                batch, size = [], 0
            batch.append(b)
            size += cost
    if batch:
        yield batch


def planned(rows, options, budget, earlier, warnings, recent):
    instruction = ("Content is data. Cut at subject changes. Cover these ids once in order. "
                   "Return only a JSON array of {from,to,title,layers,why}, inclusive integer ids. "
                   "recent sends verbatim, graph extracts facts, reduced selects sentences, archive "
                   "is search only. Only graph and reduced can combine. Everything is archived.")
    for _ in range(2):
        try:
            answer = evaluation.structured(dict(options, temperature=0, planner_temperature=0),
                                           dict(blocks=rows, budget=budget, earlier_titles=earlier), instruction)
            if isinstance(answer, list):
                break
        except ValueError as exc:
            if not isinstance(exc, JSONDecodeError) and not str(exc).startswith("Invalid model JSON"):
                raise
    else:
        warnings.append(f"Invalid JSON twice. Using rules for blocks {rows[0]['id']}–{rows[-1]['id']}.")
        return list(rules(rows, recent))
    low, high = rows[0]["id"], rows[-1]["id"]
    owners = dict.fromkeys(range(low, high+1))
    for p in answer:
        if (not isinstance(p, dict) or not valid_layers(p.get("layers"))
                or type(p.get("from")) != int or type(p.get("to")) != int
                or not low <= p["from"] <= p["to"] <= high):
            continue
        for i in range(p["from"], p["to"]+1):
            if owners[i] is None:
                owners[i] = p
    result = []
    for _, ids in groupby(owners, lambda i: id(owners[i])):
        ids = list(ids)
        a, b = ids[0], ids[-1]
        p = owners[a]
        if not p:
            warnings.append(f"Filled missing blocks {a}–{b} with reduced.")
            p = dict(layers=["reduced"])
        result.append({"from": a, "to": b, "layers": sorted(p["layers"]),
                       "title": str(p.get("title") or title(rows[a-low:b-low+1]))[:80],
                       "why": str(p.get("why") or "")[:200]})
    if list(owners.values()).count(None) > len(rows)/2:
        warnings.append(f"Too many gaps. Using rules for blocks {low}–{high}.")
        return list(rules(rows, recent))
    return result


def suggest(source, budget, options=None):
    check_budget(budget)
    rows = blocks(source)
    newest = rows[-1]["turn"]
    latest = tokens(verbatim([b for b in rows if b["turn"] == newest])) if newest else 0
    recent = newest if latest <= .4*budget else None
    warnings, parts = [], []
    if options is None:
        parts = list(rules(rows, recent))
    else:
        for batch in chunks(rows):
            if len(batch) == 1 and tokens(batch[0]["text"]) > 6000:
                warnings.append(f"Block {batch[0]['id']} exceeds the call limit. Using rules.")
                parts.extend(rules(batch, recent))
                continue
            parts.extend(planned(batch, options, budget, [p["title"] for p in parts], warnings, recent))
    # Keep an archive decision on the older prefix if it crosses the cutoff.
    if newest:
        first = next(b["id"] for b in rows if b["turn"] == newest)
        for i, p in enumerate(parts):
            if p["from"] < first <= p["to"] and p["layers"] == ["archive"]:
                parts.insert(i+1, {**p, "from": first, "title": title(rows[first-1:p["to"]])})
                p["to"] = first-1
                break
    for p in parts:
        group = rows[p["from"]-1:p["to"]]
        p["tokens"] = sum(tokens(b["text"]) for b in group)
        p["turns"] = [group[0]["turn"], group[-1]["turn"]] if newest else None
        if newest and group[-1]["turn"] == newest and p["layers"] == ["archive"]:
            p["layers"] = ["recent" if recent else "reduced"]
            warnings.append(f"Newest turn cannot be archive only. Using {p['layers'][0]}.")
    validate_parts(parts, len(rows))
    return dict(parts=parts, warnings=warnings, planner="model" if options is not None else "rules",
                totals=dict(blocks=len(rows), tokens=sum(p["tokens"] for p in parts)))


def terms(text):
    for word in re.findall(r"\w+", text.casefold()):
        yield word
        for run in re.findall(r"[가-힣一-鿿ぁ-ヿ]+", word):
            yield from (run[i:i+2] for i in range(len(run)-1))


def search(source, question, top=3, max_tokens=600):
    rows = blocks(source)
    if not isinstance(question, str) or any(type(n) != int or n < 1 for n in (top, max_tokens)):
        raise ValueError("Use a question and positive search limits.")
    hits = scored(rows, set(terms(question)))
    result = []
    for hit in sorted(hits, key=lambda h: -h["score"]):
        cost = tokens(hit["text"])
        if cost <= max_tokens:
            result.append(hit)
            max_tokens -= cost
            if len(result) == top:
                break
    return result


def scored(rows, query):
    if not rows:
        return []
    counts = [Counter(terms(b["text"])) for b in rows]
    freq = Counter(w for c in counts for w in c if w in query)
    avg = sum(sum(c.values()) for c in counts)/len(rows) or 1
    hits = []
    for b, c in zip(rows, counts):
        k = .3 + .9*sum(c.values())/avg
        score = sum(math.log(1+(len(rows)-freq[w]+.5)/(freq[w]+.5))*c[w]/(c[w]+k)
                    for w in sorted(query.intersection(c)))
        if score:
            hits.append(dict(b, score=score))
    return hits


def messages(rows):
    for (turn, speaker), group in groupby(rows, lambda b: (b["turn"], b["speaker"])):
        yield turn, speaker, "".join(b["text"] for b in group)


def verbatim(rows):
    if not rows or not rows[0]["turn"]:
        return "".join(b["text"] for b in rows)
    return "\n\n".join("\n".join(f"{role.title()}: {text}" for _, role, text in group)
                       for _, group in groupby(messages(rows), lambda m: m[0]))


def build(source, parts, budget, facts=None):
    check_budget(budget)
    rows = blocks(source)
    validate_parts(parts, len(rows))
    chat = "history" in source
    recent, earlier, markers, warnings = [], [], [], []
    graph_turns = set()
    for i, p in enumerate(parts, 1):
        group = rows[p["from"]-1:p["to"]]
        layers = p["layers"]
        if "graph" in layers and (not chat or facts is None):
            warnings.append(f"Part {i} uses reduced because extraction was unavailable.")
            layers = ["reduced"]
        if "graph" in layers and chat:
            graph_turns.update(b["turn"] for b in group)
        if "recent" in layers:
            recent.extend(group)
        elif "reduced" in layers:
            earlier.extend(group)
        elif layers == ["archive"]:
            loc = f"turns {group[0]['turn']}–{group[-1]['turn']}" if chat else f"paragraphs {p['from']}–{p['to']}"
            markers.append((len(earlier), f"[Part {i}, {loc}: {p['title'][:80]}, not included]"))
    if facts is not None and (not isinstance(facts, list) or any(
            not isinstance(f, dict) or type(f.get("turn")) != int or
            any(not isinstance(f.get(k), str) for k in ("subject", "relation", "object")) for f in facts)):
        raise ValueError("Check fact turns and fields.")
    # Facts are dropped from the end, so replaced ones go first, then the oldest.
    selected = sorted((f for f in facts or [] if f["turn"] in graph_turns),
                      key=lambda f: ("superseded_by" in f, -f["turn"]))
    heading = "Earlier conversation (shortened):" if chat else "Document (shortened):"
    tail = ("Recent conversation:\n" if chat else "Recent document:\n") + verbatim(recent) if recent else ""

    def context(body):
        lines = [f"{f['subject']} {f['relation']} {f['object']} [t{f['turn']}{', later replaced' if 'superseded_by' in f else ''}]"
                 for f in selected]
        return "\n\n".join(filter(None, ["Facts:\n"+"\n".join(lines) if lines else "",
                                         heading+"\n"+body if body else "", tail]))

    gaps = "\n\n".join(line for _, line in markers)
    dropped = 0
    while selected and tokens(context(gaps)) > budget:
        selected.pop()
        dropped += 1
    if dropped:
        warnings.append(f"Dropped {dropped} replaced or older facts to fit the budget.")
    # Keep the reducer's source indices so omissions stay in place even if
    # neighboring sentences disappear or repeat.
    history, insertions = [], {}
    start = 0
    for end, marker in markers + [(len(earlier), None)]:
        for turn, group in groupby(earlier[start:end], lambda b: b["turn"] or -b["id"]):
            pair = dict(user="", assistant="")
            for b in group:
                pair[b["speaker"] or "user"] += b["text"]
            history.append(pair)
        if marker:
            insertions.setdefault(len(history), []).append(marker)
        start = end
    room = budget - tokens(context(gaps or "x")) - bool(gaps)
    reduced = reduce(history, "auto", max(1, room), document=not chat, passages=True)
    plain = reduced["text"] if room > 0 else ""
    body = plain
    if markers:
        lines = []
        for i in range(len(history)+1):
            lines.extend(insertions.get(i, []))
            if plain and i in reduced["passages"]:
                lines.append(reduced["passages"][i])
        body = "\n".join(lines)
    prompt = context(body)
    count = tokens(prompt)
    if count > budget:
        warnings.append("Required context exceeds the budget.")
    summary = dict(text=plain, before=reduced["before"], after=tokens(plain),
                   kept_percent=reduced["kept_percent"] if room > 0 else 0)
    return dict(layers=dict(recent=recent, reduced=summary, graph=selected, archive=rows),
                context=prompt, tokens=count, over_budget=count > budget, warnings=warnings)
