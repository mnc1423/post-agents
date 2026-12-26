"""Question-independent sentence selection under a rendered byte cap."""
import heapq
import re
from collections import Counter

from preprocessing.sliding_window.agent import render

BOUNDARY = re.compile(r'(?<=[.!?。？！])\s+|(?<=[。？！])(?=\S)')
SHORT = re.compile(r'(?:\b[a-z]|(?:\b[a-z]\.)+[a-z]|\b(?:mr|mrs|ms|dr|prof|jr|sr|st|vs|etc|no|fig|inc|dept|approx))\.$', re.I)
CHANGE = re.compile(r"\b(?:not|never|no|instead|correction|actually|wrong|changed)\b|n't\b|아니|않|정정|변경|없|말고|취소")
SOCIAL = re.compile(r'(?:thanks?|thank you|hello|hi|okay|ok|sure|감사합니다|고마워요|안녕하세요|네)[.!?。？！ ]*', re.I)


def units(message):
    fence = None
    for raw in message.splitlines(keepends=True):
        line = raw.rstrip('\r\n')
        if fence:
            block.append(raw)
            if line.strip().startswith(fence):
                yield ''.join(block).rstrip('\r\n')
                fence = None
        elif line.lstrip().startswith(('~~~', '```')):
            fence = line.lstrip()[:3]
            block = [raw]
        elif re.match(r'\s*(?:[-*+•] |\d+[.)] |[^:]{1,60}:\s)', line):
            yield line
        else:
            start = 0
            for match in BOUNDARY.finditer(line):
                part = line[start:match.start()]
                if part and not SHORT.search(part[-32:]):
                    yield part
                    start = match.end()
            if line[start:].strip():
                yield line[start:]
    if fence:
        yield ''.join(block).rstrip('\r\n')


def features(text):
    # Word pairs keep a new combination of familiar words valuable, such as a date.
    words = re.findall(r'\w+', text.casefold())
    return sorted({*words, *map(' '.join, zip(words, words[1:]))})


# Stop once the selected units cover this share of discounted term weight.
INFORMATION_GOAL = .85
SHORT_TOKENS = 1000


def reduce(history, keep, limit=None, *, document=False, passages=False):
    auto = keep == "auto"
    if limit is not None and (not auto or type(limit) is not int or limit < 1):
        raise ValueError("Limit requires auto and a positive whole token count.")
    if not auto and (type(keep) is not int or not 1 <= keep <= 100):
        raise ValueError("Keep auto or 1–100 percent.")
    def format_turn(turn):
        if document:
            return turn["user"]
        if passages:
            return "\n".join(role.title()+": "+text for role, text in turn.items() if text)
        return render(turn)

    original = list(map(format_turn, history))
    full = ("" if document else "\n\n").join(original)
    size = len(full.encode())
    target = size if auto else size * keep // 100
    if limit is not None:
        target = min(target, limit*4)
    capped = target < size
    rows = [(i, role, text) for i, turn in enumerate(history)
            for role in ("user", "assistant") for text in units(turn[role])]

    def result(text, count, reason=None, chosen=None):
        used = len(text.encode())
        data = dict(text=text, before=(size+3)//4, after=(used+3)//4, kept_units=count,
                    total_units=len(rows), kept_percent=100*used/size if size else 100)
        if auto:
            data["reason"] = reason
        if passages:
            data["passages"] = dict(enumerate(original)) if chosen is None else chosen
        return data

    if keep == 100:
        return result(full, len(rows))
    if auto and not capped and (size+3)//4 < SHORT_TOKENS:
        return result(full, len(rows), "short")
    terms = [features(text) for _, _, text in rows]
    freq = Counter(word for words in terms for word in words)
    weights = {word: count**-.5 for word, count in freq.items()}
    if auto:
        # Geometric series through ten occurrences, then a constant tail.
        goal = INFORMATION_GOAL * sum(weights[w] * (2*(1-.5**min(n, 10)) + max(0, n-10)*.5**10)
                                      for w, n in freq.items())
        kept = 0
    costs = []
    factors = []
    heap = []
    seen = Counter()

    def information(j):
        return sum(weights[w] * .5**min(seen[w], 10) for w in terms[j])

    copies = set()
    for j, (i, role, text) in enumerate(rows):
        cost = len(text.encode())
        costs.append(cost)
        factor = 2 if role == "user" else 1
        if i == len(history)-1:
            factor *= 1.4
        if re.search(r'\d', text):
            factor *= 1.6
        if CHANGE.search(text.casefold()):
            factor *= 1.4
        plain = ' '.join(text.casefold().split())
        if plain in copies or SOCIAL.fullmatch(plain):
            factor *= .01
        copies.add(plain)
        factors.append(factor / (cost + len(role) + 2))
        heap.append((-(factors[j] * information(j)), -j))
    heapq.heapify(heap)
    messages = set()
    turns = set()
    selected = []
    while heap:
        _, index = heapq.heappop(heap)
        j = -index
        i, role, text = rows[j]
        key = i, role
        # One separator inside a message, otherwise a label and any role break.
        cost = costs[j] + (1 if key in messages else 0 if document else len(role)+2+int(i in turns))
        if turns and i not in turns:
            cost += 2
        if cost > target:
            continue
        # Repeats only lower a score, so stale scores are upper bounds. Accepting a near tie
        # means every requeue cuts the score by a fifth, which bounds the rescoring.
        value = information(j)
        gain = factors[j] * value
        if heap and gain < -.8*heap[0][0]:
            heapq.heappush(heap, (-gain, index))
            continue
        target -= cost
        selected.append(j)
        messages.add(key)
        turns.add(i)
        seen.update(terms[j])
        if auto:
            kept += value
            if kept >= goal:
                break
    groups = {}
    for j in sorted(selected):
        i, role, text = rows[j]
        groups.setdefault(i, {}).setdefault(role, []).append(text)
    output = ['\n'.join(('' if document else role.title()+': ')+'\n'.join(parts) for role, parts in group.items())
              for group in groups.values()]
    text = '\n\n'.join(output)
    if auto and not capped and len(text.encode()) > .95*size:
        return result(full, len(rows), "dense")
    return result(text, len(selected), "limit" if auto and kept < goal and capped else "information",
                  dict(zip(groups, output)))
