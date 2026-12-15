"""Select relevant, user-supplied context without making a model call."""
import json
import re
from pathlib import Path
from time import perf_counter

from preprocessing.dictionary_summary import select as summarize_history
from preprocessing.sliding_window import select as select_window
from preprocessing.sliding_window.agent import render as render_turn


def settings(overrides=None):
    config = json.loads(Path(__file__).with_name("config.json").read_text())
    for name in ("dictionary_summary", "sliding_window"):
        defaults = json.loads((Path(__file__).resolve().parents[1]/name/"config.json").read_text())
        custom = overrides.get(name, {}) if isinstance(overrides, dict) else {}
        if not isinstance(custom, dict) or custom.keys() - defaults.keys():
            raise ValueError("Invalid memory settings")
        defaults.update(custom)
        if type(defaults["enabled"]) is not bool or any(
                type(v) is not int or v < 1 for k,v in defaults.items() if k != "enabled"):
            raise ValueError("Memory limits must be positive integers")
        config[name] = defaults
    if overrides is not None:
        if not isinstance(overrides, dict) or overrides.keys() - config.keys():
            raise ValueError("Invalid context settings")
        config.update({k:v for k,v in overrides.items() if k not in ("dictionary_summary","sliding_window")})
    if type(config["budget"]) is not int or config["budget"] < 1:
        raise ValueError("Enter a positive whole number for the input budget.")
    if any(type(config[k]) is not bool for k in ("enabled", "deduplicate", "summarize")):
        raise ValueError("Context switches must be true or false.")
    return config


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
    window = sliding_window or {}
    summary = dictionary_summary or {}
    if history and (window.get("enabled") or summary.get("enabled")):
        if not isinstance(history, list) or len(history) > 500 or any(
                not isinstance(t, dict) or not all(isinstance(t.get(k), str)
                for k in ("user", "assistant")) for t in history):
            raise ValueError("History must contain up to 500 user and assistant pairs.")
        window_label = "Recent conversation:\n"
        dict_label = "Earlier user facts:\n"
        before = estimate(window_label + "\n\n".join(map(render_turn, history)) + "\n\n" + render(blocks))
        if window.get("enabled"):
            text, turns = select_window(history, max_messages=window["max_messages"],
                max_bytes=min(window["max_tokens"] * 4, remaining - size(window_label) - 2))
            if text:
                memory = window_label + text + "\n\n"
                remaining -= size(memory)
        if summary.get("enabled"):
            text, entries = summarize_history(history, recent=turns,
                max_bytes=min(summary["max_tokens"] * 4, remaining - size(dict_label) - 2))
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
    return dict(prompt=result, before=before, after=estimate(result),
                retained_turns=turns, dictionary_entries=entries,
                changes=[dict(paragraph=i+1, reason=reasons[i]) for i in sorted(reasons)],
                ms=round((perf_counter()-start)*1000, 3))
