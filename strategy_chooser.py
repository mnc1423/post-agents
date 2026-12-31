"""Choose how much conversation to send before answering a question."""

import json
from pathlib import Path

SEARCH_BUDGET = 4000
FULL_LIMIT = 8000
ACCURACY_LIMIT = 22000
DEFAULT_RESERVE = 2000


def _check_window(window):
    if window is not None and (type(window) is not int or window <= 0):
        raise ValueError("context_window must be a positive integer or None")


def load_models(path=None):
    """Read model settings and check that each name identifies one model."""
    if path is None:
        path = Path(__file__).with_name("model_settings.json")
    models = json.loads(Path(path).read_text(encoding="utf8"))
    if not isinstance(models, dict):
        raise ValueError("Model settings must be a JSON object")
    names = {}
    for name, entry in models.items():
        if not isinstance(entry, dict) or "context_window" not in entry:
            raise ValueError(f"{name}: expected an object with context_window")
        aliases = entry.get("aliases")
        if not isinstance(aliases, list):
            raise ValueError(f"{name}: aliases must be a list")
        for label in [name, *aliases]:
            if not isinstance(label, str) or not label.strip():
                raise ValueError("Model names and aliases must be nonempty strings")
            if names.setdefault(label.casefold(), name) != name:
                raise ValueError(f"Ambiguous model name or alias: {label}")
        _check_window(entry["context_window"])
        reserve = entry.get("reserve")
        if type(reserve) is not int or reserve < 0:
            raise ValueError(f"{name}: reserve must be a nonnegative integer")
        if entry.get("strength") not in ("strong", "small"):
            raise ValueError(f"{name}: strength must be strong or small")
        if type(entry.get("measured")) is not bool:
            raise ValueError(f"{name}: measured must be a boolean")
        if not isinstance(entry.get("measured_with"), str):
            raise ValueError(f"{name}: measured_with must be text")
    return models


def choose(conversation_tokens, model=None, priority="accuracy", *, context_window=None, models=None):
    """Return the method, conversation budget and the rule that chose them."""
    if type(conversation_tokens) is not int or conversation_tokens < 0:
        raise ValueError("conversation_tokens must be a nonnegative integer")
    _check_window(context_window)
    if priority not in ("accuracy", "saving"):
        raise ValueError("priority must be accuracy or saving")
    if model is not None and not isinstance(model, str):
        raise ValueError("model must be a name or None")
    if models is None:
        models = load_models()
    entry = {}
    if model is not None:
        for name, settings in models.items():
            if any(model.casefold() == label.casefold() for label in [name, *settings["aliases"]]):
                entry = settings
                break

    measured = entry.get("measured", False)
    strong = measured and entry["strength"] == "strong"
    reserve = entry.get("reserve", DEFAULT_RESERVE)
    window = context_window if context_window is not None else entry.get("context_window")
    budget = SEARCH_BUDGET
    if window is not None:
        budget = min(budget, window - reserve)
        if budget <= 0:
            raise ValueError(f"Window of {window} leaves no conversation tokens after reserving {reserve}")

    size = conversation_tokens

    def full(rule, reason):
        if window is not None and size + reserve > window:
            return search("window", f"{size} tokens plus {reserve} reserved exceed the window of {window}")
        return dict(method="full", budget=size, rule=rule, reason=reason)

    def search(rule, reason):
        method = "read_then_search" if strong else "search"
        return dict(method=method, budget=budget, rule=rule, reason=f"{reason}, so use {budget} tokens.")

    if size <= SEARCH_BUDGET:
        return full("short", f"{size} tokens fit the search budget of {SEARCH_BUDGET}.")
    if not measured:
        return search("unmeasured", f"The model is unmeasured and {size} tokens exceed {SEARCH_BUDGET}")
    if not strong:
        return search("small", f"The model is small and {size} tokens exceed {SEARCH_BUDGET}")
    if size <= FULL_LIMIT:
        return full("strong_full", f"{size} tokens fit the strong model limit of {FULL_LIMIT}.")
    if size <= ACCURACY_LIMIT:
        if priority == "accuracy":
            return full("accuracy", f"{size} tokens fit the accuracy limit of {ACCURACY_LIMIT}.")
        return search("saving", f"At {size} tokens, saving takes priority above {FULL_LIMIT}")
    return search("long", f"{size} tokens exceed the accuracy limit of {ACCURACY_LIMIT}")
