# Review agents

[Back to the README](../README.md)

## Review an existing draft

The Python tools require Python 3.10+ and use the standard library.

```sh
python3 review.py draft.txt --evidence evidence.json
```

Run the [test suite](../tests/) from the project root with `python3 -m unittest`.

Replace draft.txt with your post. The fictional sample returns exit code 1 because the growth figure needs verification. Omit --evidence to flag likely claims for manual review.

* Security checks for common credential patterns, private key headers and email addresses. A match puts the post on hold and skips fact checking to avoid repeating flagged text.
* Fact checking compares sentences with a JSON object mapping approved claims to source references. It ignores whitespace differences and trailing sentence punctuation. Numbers and selected English phrases trigger review for unmatched sentences. It cannot validate sources or catch every claim.
* Behavior checks assistant replies for automatic praise, guarantees, claims of personal experience and excess follow-ups. Its [profile](../agents/style/README.md) also builds an optional system prompt for your model. The internal ID remains `style`.

The JSON report uses one-based line numbers. Exit codes are 0 for no flags, 1 for review and 2 for a hold or input error. Input errors go to stderr. Keep reports private because missed sensitive content may appear in quoted claims. Review drafts manually before publishing. The review CLI runs locally.

## Normal generation by default

Use [generation.py](../generation.py) with a synchronous function that returns text. The default calls your function once, skips all agents and returns the text with a null report. A missing report means unchecked. With review enabled, inspect the decision before publishing.

```python
from generation import generate

def my_generator():
    return "We opened 3 new studios in May."  # Replace with your model call

post, report = generate(my_generator)  # Normal generation
# Alternatively, opt in for a new generation
post, report = generate(my_generator, mode="sequential")
```

The wrapper accepts `off` (default), `sequential` or `parallel`. Calling review.py directly explicitly requests a review.

## Execution settings

Edit [settings.json](../settings.json) to set the default for review() and the review CLI. For example, to run the fact checker and behavior checker concurrently after security clears the draft, use

```json
{
  "mode": "parallel",
  "order": ["security", "facts", "style"]
}
```

- `sequential` (default) runs one agent at a time. Swap facts and style in the list to change their order.
- `parallel` runs eligible nonblocking agents in a thread pool. The list controls report order. Completion order can vary. Threads may add overhead for these short local checks and are most useful for agents waiting on I/O.
- Blocking agents always run first, one at a time. A hold still skips agents without `run_on_hold`.
- `links` stores custom dependencies as pairs of node IDs. For example, `[["$draft","security"],["security","facts"],["facts","style"],["style","$report"]]` runs Facts before Behavior. Switching to parallel mode still respects each dependency. Use `null` or omit the field for automatic scheduling.
- `positions` maps node IDs to canvas coordinates such as `{"style":[440,152]}`. Moving a box alone has no effect on execution.
- `order` sets priority within each group or linked stage. Use unique folder names. Unlisted agents follow listed agents in manifest order. Use `[]` to rely entirely on manifest ordering. Selection still uses enabled flags or explicit agent names.

Override the mode once with `python3 review.py draft.txt --mode parallel` or `review(post, mode="parallel")`. Concurrent agents should treat evidence as read-only.

## Framework outline

[Security settings](../agents/security/README.md) · [Behavior settings](../agents/style/README.md) · [Fact check settings](../agents/facts/README.md)

The diagram shows plain generation and the default sequential review path. Each agent reads the original draft. Findings accumulate in a single JSON report.

```mermaid
flowchart TD
    P[Prompt and selected model] --> Q{Apply agent chain?}
    Q -->|Off by default| X[Optional context optimization]
    X --> U[Generate unchecked draft]
    Q -->|On| V[Validate links and apply enabled Behavior instructions]
    V --> Y[Optional context optimization]
    Y --> W[Generate draft]
    W --> B[Select agents and schedule stages]
    A[Existing draft for review] --> B
    S[Settings and custom links] --> B
    M[Agent manifests] --> B
    B --> C[Security]
    C --> D{Security finding?}
    D -->|Yes| E[Behavior runs on hold]
    E --> F[Skip facts]
    F --> G[hold]
    D -->|No| H[Behavior]
    H --> I[Facts]
    T[Optional evidence] --> I
    I --> J{Any actionable findings?}
    J -->|Yes| K[review]
    J -->|No| L[no flags]
    G --> R[JSON report]
    K --> R
    L --> R
```

A report entry of `[]` means the agent ran and returned no findings. A value of `null` means a hold prevented it from running. Unselected agents have no entry.

## Shared manifest settings

Edit an agent's `manifest.json` to change when it runs. Edit its `config.json` to change what it checks. Changes take effect on the next review.

| Field | Type | Effect |
|---|---|---|
| `display_name` | String | Human-readable label. The CLI and report use the folder name. |
| `enabled` | Boolean | Includes the agent in the default run when true. |
| `blocking` | Boolean | Runs in the first group and puts the draft on hold for any actionable finding when true. |
| `loading_order` | Integer | Lower numbers run first among unlisted agents within each group. Folder names break ties alphabetically. |
| `run_on_hold` | Boolean | Allows execution after a hold. Defaults to false when omitted. |

Python overrides replace individual config keys for one call. Lists are replaced in full. Overrides do not change the manifest or write to disk.

## Independent agents

Each folder under agents/ contains manifest.json for activation and ordering, config.json for review rules, and agent.py for implementation. This Python design borrows the manifest approach from [SillyTavern extensions](https://docs.sillytavern.app/for-contributors/writing-extensions/). It runs independently of SillyTavern.

```sh
python3 review.py draft.txt --agent security
python3 review.py draft.txt --agent facts --evidence evidence.json
python3 review.py draft.txt --agent style
```

Repeat --agent to combine agents. Explicit selection overrides enabled flags and skips all unselected checks, including security. Use the default pipeline for sensitive drafts.

Edit agents/style/config.json to change the persona, behavior rules or question limit. Edit agents/facts/config.json for claim keywords and agents/security/config.json for regex rules. Python callers can override individual settings for one review.

```python
from review import review

report = review("Any questions?", only=["style"],
                overrides={"style": {"max_questions": 0}})
```

To add a trusted agent, copy a folder to a new Python identifier under agents/. Set display_name, enabled, loading_order and blocking in its manifest. Implement run(post, evidence, settings) to yield dictionaries. Set informational to true for results that need no action. Blocking agents run first, then other agents, each group following settings.json and then loading_order. A hold skips remaining agents unless run_on_hold is true. Only enable this for checks that never quote or transmit the draft. Skipped results are null.

## Benchmark results

Measured with the default Behavior profile and optional writing checks off.

Normal generation takes **G** milliseconds with zero review time. With review enabled, total time is approximately **G + the added time below**. The benchmark replays a saved draft to isolate review time. The replay column measures returning cached text, not model inference.

| Words | Runs per mode | Replay without review | Sequential added | Parallel added |
|---|---:|---:|---:|---:|
| 17 | 500 | 0.000900 ms | +0.538 ms | +1.495 ms |
| 1,700 | 100 | 0.001800 ms | +13.470 ms | +14.743 ms |

### Separate command-line process

If your app launches review.py after generation, add the full CLI time below instead of the in-process overhead above. Skipping review launches no process.

| Workload | Runs per mode | Sequential | Parallel | Parallel difference |
|---|---:|---:|---:|---:|
| Fresh CLI process, sample draft | 80 | 40.455 ms | 43.275 ms | +2.820 ms (+7.0%) |

Run `python3 benchmark.py` to repeat the tests. These are median wall-clock times on Linux x86-64 with Python 3.13.12. Added times subtract the unrounded baseline median from each review median. The script rotates execution order and discards five warm-up runs per mode. It checks that text stays unchanged and both review modes agree.

The longer input repeats the sample 100 times. In-process tests preload the draft and evidence and include reading the agent settings. CLI tests include interpreter startup, file reads, captured JSON output and shutdown. Sequential review was faster for both local workloads. Thread overhead and machine load can affect results.
