"""Select relevant, user-supplied context without making a model call."""
import re
from time import perf_counter

from preprocessing.dictionary_summary import select as summarize_history
from preprocessing.sliding_window import select as select_window, shorten
from preprocessing.sliding_window.agent import MIN_EXCERPT, render as render_turn


# Settings validation now lives in preprocessing.settings so the dashboard can use it independently.
STOP_WORDS = frozenset(
    "a an the is are to of at in on as and or for about from with by it this that "
    "please write me tell give one sentence".split()
)


def terms(text):
    return set(re.findall(r"\w+", text.casefold())) - STOP_WORDS


def optimize(prompt, context="", *, system="", budget=2048, deduplicate=True, summarize=True,
             history=None, dictionary_summary=None, sliding_window=None):
    start = perf_counter()
    if not all(isinstance(s, str) for s in (prompt, context, system)) or not prompt.strip():
        raise ValueError("Enter a prompt before previewing context.")
    if type(budget) is not int or budget < 1:
        raise ValueError("Invalid input budget")

    def size(s):
        return len(s.encode("utf-8"))

    memory = ""
    def render(items):
        return memory + ("Reference notes:\n" + "\n\n".join(items) + "\n\nRequest:\n" + prompt if items else prompt)

    def estimate(text):
        return (size(system) + size(text) + 3) // 4

    blocks = [b.strip() for b in re.split(r"\n[ \t]*\n+", context.replace("\r\n", "\n")) if b.strip()]
    if len(blocks) > 2000:
        raise ValueError("Use at most 2,000 context paragraphs.")
    query = terms(prompt)
    seen = set()
    selected = {}
    candidates = []
    reasons = {}
    for i, text in enumerate(blocks):
        if text.startswith("! "):
            selected[i] = text
    if estimate(render(selected.values())) > budget:
        raise ValueError("The prompt, system instructions and pinned notes exceed the budget. Raise it or shorten them.")
    remaining = 4 * budget - size(system) - size(render(selected.values()))
    before = estimate(render(blocks))
    turns = entries = 0
    shortened = False
    window = sliding_window or {}
    summary = dictionary_summary or {}
    if history and (window.get("enabled") or summary.get("enabled")):
        if not isinstance(history, list) or len(history) > 500 or any(
                not isinstance(t, dict) or not all(isinstance(t.get(k), str)
                for k in ("user", "assistant")) for t in history):
            raise ValueError("History must contain up to 500 user and assistant pairs.")
        cite = summary.get("enabled") and summary.get("cite_turns", False)
        def window_heading(first):
            return f"Recent conversation (turns {first}–{len(history)}):\n" if cite else "Recent conversation:\n"
        window_label = window_heading(len(history))
        dict_label = ("Earlier user facts, with the turn that stated each one. Later turns may have changed them:\n"
                      if cite else "Earlier user facts:\n")
        before = estimate(window_label + "\n\n".join(map(render_turn, history)) + "\n\n" + render(blocks))
        if window.get("enabled"):
            space = min(window["max_tokens"] * 4, remaining - size(window_label) - 2)
            text, turns = select_window(history, max_messages=window["max_messages"], max_bytes=space)
            if not text and window.get("shorten_newest") and window["max_messages"] >= 2:
                if summary.get("enabled") and not summary.get("keep_all"):
                    # Leave enough for shorten(), including the turn labels.
                    minimum = MIN_EXCERPT + size(render_turn(dict(user="", assistant="")))
                    available = remaining - size(window_label) - size(dict_label) - 4
                    facts, _ = summarize_history(history, cite_turns=cite,
                                                 max_bytes=min(summary["max_tokens"] * 4, space // 2,
                                                               available - minimum))
                    if facts:
                        space = min(space, available - size(facts))
                text = shorten(history[-1], space)
                shortened = bool(text)
                turns = int(shortened)
            if text:
                memory = window_heading(len(history) - turns + 1) + text + "\n\n"
                remaining -= size(memory)
        if summary.get("enabled"):
            # Keep the window bounded even when dictionary facts can exceed the budget.
            limit = None if summary.get("keep_all") else min(
                summary["max_tokens"] * 4, remaining - size(dict_label) - 2)
            text, entries = summarize_history(history, recent=0 if shortened else turns,
                                              max_bytes=limit, cite_turns=cite)
            if text:
                prefix = dict_label + text + "\n\n"
                memory = prefix + memory
                remaining -= size(prefix)
    if not selected:
        remaining -= size(render([""])) - size(render([]))
    for i in reversed(range(len(blocks))):
        text = blocks[i]
        if i in selected:
            continue
        if deduplicate and text in seen:
            reasons[i] = "duplicate"
            continue
        seen.add(text)
        candidates.append((len(query.intersection(terms(text))), i))

    for _, i in sorted(candidates, reverse=True):
        text = blocks[i]
        space = remaining - (2 if selected else 0)
        if size(text) > space:
            reasons[i] = "over budget"
            if not summarize or space < 1:
                continue
            sentences = re.split(r"(?<=[.!?。！？])\s+", text)
            fits = [s for s in sentences if s and size(s) <= space and query.intersection(terms(s))]
            if not fits:
                continue
            text = max(fits, key=lambda s: len(query.intersection(terms(s))))
            reasons[i] = "excerpt"
        selected[i] = text
        remaining = space - size(text)
    result = render([selected[i] for i in sorted(selected)])
    after = estimate(result)
    saved = max(0, before - after)
    return dict(prompt=result, before=before, after=after, saved=saved,
                saved_percent=round(saved / before * 100, 1) if before else 0,
                retained_turns=turns, shortened_turn=shortened, dictionary_entries=entries,
                changes=[dict(paragraph=i+1, reason=reasons[i]) for i in sorted(reasons)],
                ms=round((perf_counter()-start)*1000, 3))
