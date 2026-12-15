"""Local review pipeline for generated posts."""
from chain import stages
import argparse
import json
import os
import importlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


ROOT = Path(os.getenv("POST_DATA", Path(__file__).resolve().parent)) / "agents"


def discover():
    registry = {}
    for path in sorted(ROOT.glob("*/manifest.json")):
        name = path.parent.name
        manifest = json.loads(path.read_text())
        if not name.isidentifier() or name == "decision":
            raise ValueError(f"Invalid agent name {name}")
        if type(manifest["enabled"]) is not bool or type(manifest["blocking"]) is not bool:
            raise ValueError(f"Invalid flags in {path}")
        registry[name] = manifest
    return registry


def review(post, evidence=None, *, only=None, overrides=None, mode=None, order=None, links=None):
    if not post.strip():
        raise ValueError("Enter a draft before reviewing.")
    registry = discover()
    selected = set(only) if only is not None else {
        name for name, meta in registry.items() if meta["enabled"]
    }
    if not selected or selected - registry.keys():
        raise ValueError("Select valid agents from " + ", ".join(registry))
    config = json.loads((ROOT.parent / "settings.json").read_text())
    if not isinstance(config, dict):
        raise ValueError("settings.json must contain an object")
    if mode is None:
        mode = config.get("mode", "sequential")
    if mode not in ("parallel", "sequential"):
        raise ValueError("Choose parallel or sequential mode")
    if order is None:
        order = config.get("order", [])
    if (not isinstance(order, list)
            or any(not isinstance(n, str) or n not in registry for n in order)
            or len(order) != len(set(order))):
        raise ValueError("order must list unique known agent names")
    ranks = {name: index for index, name in enumerate(order)}

    def priority(name):
        meta = registry[name]
        return (not meta["blocking"], ranks.get(name, len(order)),
                meta["loading_order"], name)

    def execute(name):
        settings = json.loads((ROOT / name / "config.json").read_text())
        settings.update((overrides or {}).get(name, {}))
        module = importlib.import_module(f"agents.{name}.agent")
        return list(module.run(post, evidence or {}, settings))

    report = {}
    decision = "no flags"
    names = sorted(selected, key=priority)
    if links is None and only is None:
        links = config.get("links")
    if links is None:
        layers = [[n] for n in names if registry[n]["blocking"]]
        layers.append([n for n in names if not registry[n]["blocking"]])
    else:
        layers = stages(names, registry, links)
    for layer in layers:
        pending = []
        for name in layer:
            report[name] = None
            if decision != "hold" or registry[name].get("run_on_hold", False):
                pending.append(name)
        if mode == "parallel" and len(pending) > 1:
            with ThreadPoolExecutor() as pool:
                report.update(zip(pending, pool.map(execute, pending)))
        else:
            for name in pending:
                report[name] = execute(name)
        for name in pending:
            if any(not item.get("informational") for item in report[name]):
                if registry[name]["blocking"]:
                    decision = "hold"
                elif decision != "hold":
                    decision = "review"
    return {**report, "decision": decision}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("draft", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--agent", action="append", help="Run only this agent (repeatable)")
    parser.add_argument("--mode", choices=["parallel", "sequential"])
    args = parser.parse_args()
    try:
        data = json.loads(args.evidence.read_text()) if args.evidence else {}
        if not isinstance(data, dict):
            raise ValueError("Evidence must map claims to sources.")
        result = review(args.draft.read_text(), data, only=args.agent, mode=args.mode)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    raise SystemExit({"hold": 2, "review": 1, "no flags": 0}[result["decision"]])
