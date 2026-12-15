"""Compare elapsed times and verify identical JSON reports for the sample draft."""
import json
import platform
import subprocess
import sys
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from generation import generate

ROOT = Path(__file__).resolve().parent
MODES = ("sequential", "parallel")


def cli(mode):
    result = subprocess.run(
        [sys.executable, "review.py", "draft.txt", "--evidence", "evidence.json",
         "--mode", mode], cwd=ROOT, capture_output=True
    )
    if result.returncode != 1:
        raise RuntimeError(result.stderr.decode() or "Expected a review decision")
    return result.stdout


def measure(label, run, pairs):
    times = {mode: [] for mode in MODES}
    expected = run("sequential")
    for i in range(pairs + 5):
        for mode in (MODES if i % 2 else MODES[::-1]):
            start = perf_counter_ns()
            result = run(mode)
            elapsed = (perf_counter_ns() - start) / 1e6
            if result != expected:
                raise ValueError(f"Report mismatch in {label}, {mode}")
            if i >= 5:
                times[mode].append(elapsed)
    seq, par = (median(times[m]) for m in MODES)
    print(f"| {label} | {pairs} | {seq:.3f} ms | {par:.3f} ms | "
          f"{par-seq:+.3f} ms ({100*(par/seq-1):+.1f}%) |")


def overhead(post, evidence, rounds):
    modes = ("off", *MODES)
    samples = {mode: [] for mode in modes}

    def replay():
        return post

    expected = generate(replay, mode="sequential", evidence=evidence)[1]
    for i in range(rounds + 5):
        offset = i % 3
        for mode in modes[offset:] + modes[:offset]:
            report = None
            start = perf_counter_ns()
            text, report = generate(replay, mode=mode, evidence=evidence)
            elapsed = (perf_counter_ns() - start) / 1e6
            if text != post or report != (None if mode == "off" else expected):
                raise ValueError(f"Unexpected output in {mode}")
            if i >= 5:
                samples[mode].append(elapsed)
    base, seq, par = (median(samples[m]) for m in modes)
    print(f"| {len(post.split()):,} | {rounds} | {base:.6f} ms | "
          f"+{seq-base:.3f} ms | +{par-base:.3f} ms |")


if __name__ == "__main__":
    draft = (ROOT / "draft.txt").read_text()
    evidence = json.loads((ROOT / "evidence.json").read_text())
    print(platform.system(), platform.machine(), platform.python_version())
    print("| Words | Runs per mode | Replay without review | Sequential added | Parallel added |")
    print("|---|---:|---:|---:|---:|")
    for copies, rounds in [(1, 500), (100, 100)]:
        overhead((draft.rstrip() + "\n") * copies, evidence, rounds)
    print()
    print("| Workload | Runs per mode | Sequential | Parallel | Parallel difference |")
    print("|---|---:|---:|---:|---:|")
    measure("Fresh CLI process, sample draft", cli, 80)
