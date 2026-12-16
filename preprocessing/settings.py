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
