# Both images use the same defaults and validation without importing the optimization engine.
import json
from pathlib import Path


def settings(overrides=None):
    config = json.loads((Path(__file__).parent / "context_optimizer" / "config.json").read_text())
    for name in ("dictionary_summary", "sliding_window"):
        defaults = json.loads((Path(__file__).parent/name/"config.json").read_text())
        custom = overrides.get(name, {}) if isinstance(overrides, dict) else {}
        if not isinstance(custom, dict) or custom.keys() - defaults.keys():
            raise ValueError("Invalid memory settings")
        defaults.update(custom)
        for key, value in defaults.items():
            if key in ("enabled", "keep_all", "cite_turns", "shorten_newest"):
                if type(value) is not bool:
                    raise ValueError("Memory switches must be true or false.")
            elif type(value) is not int or value < 1:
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
