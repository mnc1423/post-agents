# Post review agents

Generate posts using Hugging Face, Gemini, Claude or an OpenAI-compatible model, then optionally review them with Security, Behavior and Facts. You can also review an existing draft without a model.

## Quick start

| Choose a setup | Run in the project directory | Open |
|---|---|---|
| [Docker Compose](#docker-compose) | `docker compose up -d --build` | [Dashboard on 8766](http://127.0.0.1:8766) |
| [Native Python](#local-dashboard) | `python3 dashboard.py` | [Dashboard on 8765](http://127.0.0.1:8765) |

The supplied Compose configuration connects to a local OpenAI-compatible server or a configured API provider. Choose an installed model or configure an API provider. Turn on **Apply agent chain after generation** to include review. Leave it off for plain generation.

## Review an existing draft

The Python tools require Python 3.10+ and use the standard library.

```sh
python3 review.py draft.txt --evidence evidence.json
```

Run the [test suite](tests/) from the project root with `python3 -m unittest`.

Replace draft.txt with your post. The fictional sample returns exit code 1 because the growth figure needs verification. Omit --evidence to flag likely claims for manual review.

* Security checks for common credential patterns, private key headers and email addresses. A match puts the post on hold and skips fact checking to avoid repeating flagged text.
* Fact checking compares sentences with a JSON object mapping approved claims to source references. It ignores whitespace differences and trailing sentence punctuation. Numbers and selected English phrases trigger review for unmatched sentences. It cannot validate sources or catch every claim.
* Behavior checks assistant replies for automatic praise, guarantees, claims of personal experience and excess follow-ups. Its [profile](agents/style/README.md) also builds an optional system prompt for your model. The internal ID remains `style`.

The JSON report uses one-based line numbers. Exit codes are 0 for no flags, 1 for review and 2 for a hold or input error. Input errors go to stderr. Keep reports private because missed sensitive content may appear in quoted claims. Review drafts manually before publishing. The review CLI runs locally.

## Build a knowledge graph

[The graph builder](knowledge_graph.py) produces a JSON snapshot from the files you supply. It currently supports
`product or service → depends_on → service` and `service → owned_by → team`. A dependency subject
is a service if it appears anywhere in the build as an `owned_by` subject or a `depends_on` object.
A structured input file is a JSON array:

```json
[
  {"subject":"Atlas","relation":"depends_on","object":"Invoice Matching"},
  {"subject":"Invoice Matching","relation":"owned_by","object":"Billing"},
  {"subject":"Billing team","relation":"alias_of","object":"Billing"}
]
```

```sh
python3 knowledge_graph.py facts.json
python3 knowledge_graph.py facts.json launch-notes.md --model YOUR_LOCAL_MODEL_ID
```

Structured imports make no model calls. Markdown and text inputs (up to 12,000 characters each) are
sent to the selected provider for extraction; the default is the configured local model endpoint.
Save stdout to a new file to keep the snapshot. Rebuild from the desired source files after changes.

Names of the same type merge across differences in case, whitespace, hyphens, and underscores.
The graph displays the first spelling it encounters, or the canonical spelling given by an
`alias_of` record. Declare aliases in JSON. They apply across files in any order, can chain,
and create no nodes or edges by themselves. Cycles, self-aliases, and contradictory targets
are errors.

Each relationship cites a structured record number or an exact source quote. Prose quote matching
ignores whitespace differences and preserves the source passage. The quote must mention both
entity names or their declared aliases as whole names. Matching allows Korean particles attached
to names. Relationships from an entity to itself are invalid after alias resolution. Review
whether each quote supports the relationship before relying on it. Invalid prose relationships appear under `skipped` in the
snapshot and in the graph results. A nonempty extraction with no valid relationships fails, as does
any invalid structured record. Competing owner claims are reported without discarding either claim.
This tool builds the graph only; generation and the context optimizer do not query it yet.
In [Memory Lab](http://127.0.0.1:8768/#graph), open **Knowledge graph**, expand
**Build a graph from files**, choose source files, and click **Build graph**.
File graphs are separate from conversation memory. Use **Try example** to inspect
nodes, relationships, and their evidence
without a running model. **Find an entity** filters the graph to relationships connected to matching
names. Try searching for `Billing` in the example to see who owns Invoice Matching.

### Conversation graph API

Memory Lab's local backend accepts paired `user` and `assistant` messages at
`POST /graph-extract`. Send `turns`, a one-based `first_turn`, and a local `model` ID.
Each request makes one model call and accepts up to 12,000 characters of message text.
The response contains quote-backed `facts` with turn and speaker attribution, plus
`skipped` records with reasons. Model relations can use up to four words and 40
characters. Whole user-message lines in `Key: value` or `Key = value` form also
produce facts, using the dictionary summary’s field rule. Use smaller chunks if the model runs out of context
or truncates its reply.

Send the combined `facts` to `POST /graph-merge` for deduplicated facts and compact
text built from source quotes. Shared quotes appear once per turn, and the text
marks superseded evidence as earlier when it supports only superseded facts.
Later values supersede earlier ones for `is`, `scheduled_for`, and `located_at`. Both endpoints use the
Memory Lab `X-Editor: 1` request header.

## Docker Compose
<!-- The diagram shows the two Compose services, not the optional standalone build. -->

```mermaid
flowchart TD
    browser["Browser"] <-->|"127.0.0.1:8766"| dashboard
    subgraph network["Docker Compose network"]
        dashboard["Post Agents · dashboard<br/>Generation and post-review"]
        optimizer["Token Optimizer · optimizer<br/>Context selection and memory"]
        dashboard -->|"POST /optimize · port 8767 (internal only)"| optimizer
        optimizer -->|"Optimized prompt and token estimates"| dashboard
    end
    dashboard <-->|"Prompt and draft"| model["LLM provider<br/>Local compatible server or remote API"]
    dashboard <-->|"/data"| loadout[("loadout volume")]
```

From the project directory, use the supplied .env or copy .env.example to .env if missing. Docker Compose reads it automatically. Keep the file private.

```sh
docker compose up -d --build
docker compose ps
docker compose logs -f dashboard optimizer
```

Compose starts two services. `dashboard` handles generation and post-review, owns the loadout volume and receives model credentials. `optimizer` runs context selection and conversation memory without credentials or a volume. Its port 8767 is not published to the host. When optimization is enabled, the dashboard sends the prompt, context, history, system instructions and optimizer options to `POST /optimize` over the Compose network. If the service goes down, enabled requests fail before generation; turn optimization off to bypass it. Native Python uses the in-process optimizer unless `OPTIMIZER_URL` is set.

Open [the container dashboard](http://127.0.0.1:8766). Docker Desktop on Windows with WSL can use `docker.exe compose` for the same commands. The container does not install model weights or require GPU passthrough.

| Variable | Purpose |
|---|---|
| DASHBOARD_PORT | Port on localhost and in the container. Defaults to 8766 so native Python can use 8765. |
| LLM_PROVIDER | Initial selection of local, huggingface, api, gemini or claude |
| LLM_MODEL | Initial model ID. Use a model available from the selected provider. |
| LOCAL_BASE_URL | HTTP base URL for a local compatible server, including /v1 |
| HF_BASE_URL | Hugging Face router base URL, including /v1 |
| HF_TOKEN | Hugging Face access token for the configured router |
| API_BASE_URL | HTTPS base URL for the cloud provider, including /v1 |
| API_KEY | Optional server key for the configured API base only. A manually entered key takes precedence. |
| GEMINI_BASE_URL | Gemini API root including /v1beta |
| GEMINI_API_KEY | Google Gemini key for the configured Gemini endpoint |
| CLAUDE_BASE_URL | Anthropic API root including /v1 |
| ANTHROPIC_API_KEY | Claude key for the configured Anthropic endpoint |

Apply .env edits with `docker compose up -d`. Run `docker compose down` to stop and remove both containers while keeping the loadout volume. The first start copies settings, agent JSON, draft and evidence into that volume. Container edits are independent from the native dashboard. Rebuilding leaves existing volume settings intact. Back up the volume before replacing it.

Keep private drafts and evidence out of the build directory. Docker copies draft.txt, evidence.json and agent configurations into the image. The API key in .env stays out of the image and dashboard state. Anyone with Docker administration access can inspect environment variables. Keep the dashboard bound to localhost on a trusted computer. On native Linux configure a host address reachable from the container or use a model service on the same Docker network.

### Context Optimizer only

Start just the optimizer in its own Compose project. It listens on localhost and
shares the optimizer build and health check from `compose.yaml`.

```sh
docker compose -f compose.optimizer.yaml up -d --build --wait
curl -fsS http://127.0.0.1:8767/health
```

To use it from a native dashboard, run `export OPTIMIZER_URL=http://127.0.0.1:8767`
before starting `python3 dashboard.py` or `python3 memory_dashboard.py` in that shell.
If port 8767 is busy, set `OPTIMIZER_PORT` before starting Compose and use that
port in both URLs. Without `OPTIMIZER_URL`, native dashboards optimize locally.

Stop only this project with `docker compose -f compose.optimizer.yaml down`.

### Standalone Docker

```sh
docker build --target standalone -t post-agents:standalone .
docker run --rm --env-file .env -p 127.0.0.1:8766:8766 -v post-agents-data:/data post-agents:standalone
```

This optional single-container build runs optimization in process and uses a separate named volume. Match both port numbers to DASHBOARD_PORT if changed. Stop Compose first if using the same port.

## Local dashboard

Run `python3 dashboard.py` in the project directory and open [the editor](http://127.0.0.1:8765). Native Python reads exported environment variables. It does not load `.env` automatically. The Docker host addresses in `.env.example` are intended for containers. Stop the server with Ctrl+C. Use it on a trusted local machine.

### Generate before review

Choose a model source and verify its endpoint. For cloud providers enter a session key or leave it blank to use the configured server key. Click **Load models** and choose a model, or enter a model ID directly. Write a prompt and click **Generate**.

| Model source | Default endpoint | Authentication |
|---|---|---|
| [Google Gemini](https://ai.google.dev/api/generate-content) | https://generativelanguage.googleapis.com/v1beta | GEMINI_API_KEY |
| [Anthropic Claude](https://platform.claude.com/docs/en/api/messages/create) | https://api.anthropic.com/v1 | ANTHROPIC_API_KEY |
| Hugging Face Inference Providers | https://router.huggingface.co/v1 | HF_TOKEN |
| OpenAI-compatible API | https://api.openai.com/v1 | API_KEY |
| Local OpenAI-compatible | http://127.0.0.1:1234/v1 | None |

Use a base URL without a model name or operation suffix. Each endpoint must implement the selected provider’s protocol. Local addresses must be HTTP loopback or the exact configured local endpoint. Session keys clear when the source or endpoint changes. Server keys apply only to the matching provider and configured base. **Save loadout** excludes provider settings. To change startup defaults edit .env, including LLM_PROVIDER and a matching LLM_MODEL. Clear LLM_MODEL to select from the model list.
- Local OpenAI-compatible servers use a loopback HTTP base URL including the API prefix, for example `http://127.0.0.1:1234/v1`.
- API mode uses an HTTPS OpenAI-compatible base URL and a bearer key. Verify the host before loading models or generating. Both actions send the key to that host. Generation sends your prompt and any active Behavior instructions and may incur charges. The dashboard does not save the key, prompt or generated text to the loadout. Post-generation security checks cannot protect prompts sent to a provider.
- Hugging Face mode uses the OpenAI-compatible Inference Providers router. Enter a Hugging Face token and a model ID available through the router. Requests leave the local machine and may incur provider charges.

Generation alone is the default. Turn on **Apply agent chain after generation** to validate the current links, apply the enabled Behavior profile as system instructions, generate once and review the resulting text. Timings separate model response time from review time. Edit the draft and click **Run review** to check it again without another model call.


### Optimize context before generation

Turn on **Optimize context before generation** independently of review. Paste blank-line-separated notes and pin important paragraphs with a leading `! `. Choose an estimated input budget and click **Preview model input** to inspect the user message before generation. The **Context Optimizer** summary shows estimated tokens before and after, tokens saved, percentage reduction, changed paragraph numbers and preprocessing time. Save loadout stores preferences without saving note text.

The dashboard is split into three pages: **Generate** for model requests and generation-time context settings, **Context Optimizer** for file-based optimization tests without an LLM call, and **Review & Agents** for draft review and agent-chain editing. Use **Test Context Optimizer** to load a local `.txt` or Markdown file and run optimization without generating a response or contacting an LLM. Enter the test instruction, run the test, and inspect the optimized text and token savings. The repository includes a token-heavy example at [tests/context_optimizer_demo.txt](tests/context_optimizer_demo.txt).

For conversation-memory testing, use [tests/conversation_memory_demo.txt](tests/conversation_memory_demo.txt). It contains 22 labeled User/Agent turns with facts introduced early and referenced in later follow-ups.

The [context optimizer](preprocessing/context_optimizer/README.md) uses keyword overlap, duplicate removal and optional sentence extraction. It keeps the request and pinned notes intact. If those or the system instructions exceed the estimated budget, generation stops. With optimization off, reference notes are ignored.

### Conversation memory

Enable **Optimize context before generation**, then open **Conversation memory**. Both strategies start off. Enable either one or both for hybrid memory. Save loadout persists the switches and limits. Memory works independently of the post-generation checks.

| Strategy | Default cap | Selection |
|---|---|---|
| [Sliding window](preprocessing/sliding_window/README.md) | 20 messages and 4,096 estimated tokens | Latest complete user and assistant pairs |
| [Dictionary summary](preprocessing/dictionary_summary/README.md) | 1,024 estimated tokens | Latest explicit user facts such as `Project: Atlas` from outside the window |

The shared 2,048-token input budget takes priority. The optimizer protects the current request, system instructions and pinned notes, then allocates space to recent pairs, older facts and optional reference notes in that order. Raise the overall budget if your model allows more. The preview shows estimated tokens, retained pairs, dictionary entries and the assembled user message.

Try generating with `Project: Atlas` on its own line in the first prompt. Enter a follow-up question and preview the input. History begins when memory is enabled. The dashboard records original prompts and generated replies, excluding held turns, manual edits and separate reference notes. Switching off memory pauses collection and use. Clear history removes the current model’s turns.

By default history lives in the tab until reload. The optional browser persistence checkbox saves raw turns unencrypted in local storage. The dashboard keeps up to 500 turns and about 600 KB per provider, endpoint and model. The browser sends retained history to the dashboard for selection. The chosen model receives the selected context. Clear history before sharing a device or changing accounts at the same endpoint.

### Edit the review chain

Drag a box by its dotted handle or focus the handle and press the arrow keys. Positions control appearance. Links control when each agent runs.

- Click a right dot, then the next box’s left dot. Click a line to delete it. Clear links starts a custom chain with the boxes in place.
- For a split, connect LLM draft to Security, Security to both Behavior and Facts, then each of those to Report. Choose Parallel to run independent checks in the same stage concurrently. Sequential runs them one at a time.
- Connect every enabled box. Blocking checks must come first. Run review and Save loadout reject cycles and incomplete chains. Auto layout restores automatic links and positions.
- Save loadout stores positions and custom links in settings.json. Normal CLI reviews use saved links. Explicit agent selection with --agent runs just the selected agents independently of the saved chain. Each check reads the same draft. Links schedule reviews and do not pass rewritten text between models.

1. Toggle agents on their cards. In automatic mode, use the arrow buttons to move agents within the same priority group. Blocking agents stay first.
2. Choose Sequential or Parallel. The diagram updates immediately. Click a diagram node or Edit rules to change JSON, then Apply changes.
3. Run review tests the current selections against the draft and local evidence without saving. The displayed time measures the review call. The draft stays out of the saved configuration.
4. Save loadout updates settings.json, enabled flags in manifests and agent config files. Reset changes restores the last loaded or saved settings. Reload after external file edits.

The editor controls explicit reviews. Normal generation still skips review by default.

## Normal generation by default

Use [generation.py](generation.py) with a synchronous function that returns text. The default calls your function once, skips all agents and returns the text with a null report. A missing report means unchecked. With review enabled, inspect the decision before publishing.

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

Edit [settings.json](settings.json) to set the default for review() and the review CLI. For example, to run the fact checker and behavior checker concurrently after security clears the draft, use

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

## Framework outline

[Security settings](agents/security/README.md) · [Behavior settings](agents/style/README.md) · [Fact check settings](agents/facts/README.md)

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

## Conversation memory comparison

Run `python3 memory_dashboard.py` and open [Memory lab](http://127.0.0.1:8768).
Choose a file under **Downloaded GGUF**, set **Context size** in tokens (512 to 1,048,576, default 4,096), and click **Load model**. **Refresh** rescans the Hugging Face hub cache and `~/models` and shows the active model's context size. Loading another file or changing the active model's context size restarts the dashboard-managed server. **Cancel** stops a model that is still loading. **Unload model**, Ctrl+C, or closing the dashboard terminal releases the server. Closing a browser tab keeps it running.

Larger contexts need more memory, and a load can fail if there isn't enough. Going beyond the model's trained context can hurt quality. The launcher uses `~/.local/llama-b13435/llama-server` on port 1234. If a separate server is already running, use **Local model** to select one of its models or stop that server before loading a file. Custom endpoints support external servers only.

Select Atlas Billing, Harbor Lights, Prose corrections, Harbor Lights (extended), or Production migration
from the **Conversation demo** menu, or load a UTF-8 text file with
alternating `Turn 01 — User` and `Turn 01 — Agent` headings on separate lines.
Choose the last turn to include and enter a question. The original uses all
pairs through that turn. The optimized version uses the selected memory settings.
Choose **No memory** to compare against the question alone.
The extended demos can be previewed without a model. To generate an answer from
the full transcript, load the model with enough context or reduce the turn cutoff.
Their full transcripts are estimated at 12,000 and 16,000 tokens, so 32,768 leaves room for both.
A warning appears when a prompt may exceed the context size reported by the server.

If the newest turn is larger than the input budget, Memory Lab keeps the start and end of
each long message and marks the omitted middle with `[…]`. When a strategy keeps
nothing, the page says so, because the token savings are then meaningless.

Dictionary facts carry the turn that stated them, such as `Pier 9 [turn 1]`. The dictionary
does not understand prose, so "we moved to Hall 4" does not update `Venue: Pier 9`.
The **Prose corrections** demo tests this case. If you use `OPTIMIZER_URL`, rebuild the
optimizer service so it accepts these settings.

For **Dictionary summary** or **Summary + window**, change **Dictionary retention**
from **Fit token budget** to **Keep all facts** to retain the latest value of
every recognized user field, even beyond the summary and input budgets.
Only explicit `key: value` or `key = value` lines qualify. Memory Lab disables
unused controls and restores their values when you switch back. With **Keep
all facts**, the input budget applies only when a recent window is enabled.
**No memory** disables note generation and editing. Check prompt size before sending
the prompt to a model. This setting applies to automatic comparisons and
evaluation. Generated and edited notes remain separate versions.

**Compare answers** sends the two displayed prompts sequentially to the same
local model (default `http://127.0.0.1:1234/v1`, configurable via `LOCAL_BASE_URL`).
Compare and Evaluation use the same answer instructions and temperature 0.
Temperature 0 reduces variation in answers and grades without guaranteeing
identical output. Question generation, memory building, **Generate new context**
and graph extraction use the model server's default sampling.
The answers never enter the history. Token counts are estimates. If the full
prompt exceeds the model context, lower the turn cutoff. This dashboard runs
independently of the editor and does not change its settings.
Memory Lab reports truncated local model responses as errors, including when
no output cap is set. Local server errors include the server's message when available.

In **Optimized context**, edit the text directly or enter preservation instructions
and click **Generate new context**. Generation sends the full selected transcript
and question to the selected local model, so even a small output budget requires
room for the original input. Review generated notes for mistakes. The budget
for generated and edited text is advisory. Compare answers sends the selected
version with the same question appended. Switch back to **Automatic** to
restore the rule-based result. Versions live in the page until you reload,
replace the transcript or change the question, turn cutoff or memory settings.

### Building memory with a local model

On **Compare**, select the model and one of these strategies.

| Strategy | Output |
|---|---|
| LLM Dictionary Summary | One JSON object extracted from all selected turns in a single call |
| Hierarchical Summary | Prose notes for consecutive chunks, then merged notes |
| Hierarchical Dictionary Summary | JSON dictionaries for chunks and merges |
| Knowledge graph | Merged notes with source quotes and turn references |

For the summary strategies, set the retention level, edit **Generation prompt**
if needed, and choose **Build memory**. The model receives the extraction instructions at every
level. Retention, dates and conflict handling are model instructions and can
be imperfect. Invalid JSON or truncated responses stop the build. The output
cap applies per call. **No output cap** uses the local server's defaults.
The model's context window still applies to each call and to the final answer.

**Verbatim recent turns** reserves the newest turns outside the summary and
appends them once at the end. Clearing **Include assistant** removes assistant
text from both the summaries' input and those recent turns. The original
baseline always includes both speakers. With one level, chunk summaries stay
separate. At higher depths, intermediate levels merge the specified number
of summaries and the final level combines all remaining summaries. If the
last merge exceeds the context window, increase the depth or shorten each
summary. Open **Inspect summaries by level** for turn ranges and model output.

For **Knowledge graph**, set **Through turn**, **Turns per chunk** (default 3)
and **Verbatim recent turns**, then choose **Build memory**. Each chunk costs
one model call. Plain user `Key: value` lines are read directly without relying
on the model, and merging facts takes no model calls. **Inspect graph facts**
shows each chunk's extracted facts and skipped reasons, followed by the merged
notes. Choose **View in Knowledge graph** to browse the merged facts by
subject or explore the interactive drawing. Select a node to see its incoming
and outgoing facts, drag to pan, or use the zoom and fit controls. Search filters
both views, including source quotes. Expand a turn to see the source. Replaced
facts show the turn that replaced them. Clear **Show replaced facts** to hide
them. The graph excludes recent turns kept verbatim.

The tab shows the last graph built or reused on **Compare** or by an
**Evaluation** batch. Changing settings leaves it visible with a note until
a matching graph is selected. **Compare strategies** leaves the view alone.
Loading another transcript or reloading the page clears the conversation graph.
Extraction can miss facts. Use **Evaluation** to check which answers
the optimized context preserves.

**Evaluation** builds missing memory automatically. The page caches up to
five completed builds by settings, model and cutoff. Switching transcripts
or reloading clears the cache. For summary strategies, **Question-aware**
includes the question in the cache key and model instructions, so a batch can
cost one full build per question. Edited notes stay fixed. Batch reports count new construction
calls, time and estimated input/output tokens separately from answer time.
An existing build costs zero new calls. The JSON report includes the applicable build options
and metrics. Review it before sharing.

Run the optional browser test with `python3 -m tests.memory_browser` in an
environment with Playwright and its Chromium browser installed. The test
intercepts model requests and uses a synthetic conversation.

### Running all follow-up questions

Choose **Harbor Lights** (52 turns, 12 questions) or **Atlas Billing**
(22 turns, 6 questions). Harbor Lights follows a film festival from planning
through last-minute changes. For example, compare the venue before and after
turn 16 to see whether the latest booking replaces the provisional one.

**Harbor Lights (extended)** and **Production migration** open with a summary
prompt. Each has 12 separate evaluation questions covering early facts,
corrections, multi-turn reasoning and unanswered questions. Review their turn
references and quotes in the dataset JSON. Typed batches show accuracy by type
for each side and export it in `metrics.byType`.

Open **Evaluation** and click **Run all questions** to compare both contexts for every preset.
Automatic mode rebuilds the optimized prompt for each question using the
current settings. Edited or generated notes stay fixed across questions.
Questions that require a later turn are skipped. Generated questions use
the selected transcript through the cutoff and require that cutoff for reuse.

### Batch accuracy in Memory Lab

1. On **Compare**, select the transcript, cutoff, memory mode and local model.
   Open [Evaluation](http://127.0.0.1:8768/#evaluate) from the header.
   Switching pages keeps the selected context version and results in memory.
   Reloading starts a new session with the default demo.
2. Choose **Generate questions** for 1–20 new questions from the original
   context. The dashboard reports dropped items and short batches. If at least one
   question is valid, the retained questions replace the current set. Quote matching
   ignores whitespace differences and preserves the source passage. Review the
   reference answers before testing. Save and reload JSON to compare settings
   on the same questions. Custom sets accept up to 100 entries such as
   `[{"question":"Which city?","expected":"Seoul"}]`.
3. **Run all questions** sends each prompt independently without reference
   answers. Exact matches pass directly. The question and judge model grades
   remaining answers against the reference at temperature 0. Allow up to four
   model calls per question.
   The first tested question starts with the original prompt and later tested
   questions alternate which side goes first. Repeated runs of a question also
   alternate. Skipped questions and prompt
   preparation failures do not advance the order. Alternating balances order
   effects, though prompt caching can still affect answer times.
   Generation and testing send original content to the local model.
   Use a model with enough input space for the full source.
   **Runs per question** repeats each question with a different seed and
   reports the range across runs. Raise **Answer temperature** above 0 to
   measure variation. Each run adds up to four calls per question.
   To use a different judge with one local server, finish the batch, load another
   model, and click **Regrade answers**. If the server offers several models,
   choose one under **Question and judge model** instead.
4. Inspect individual answers, judge explanations, estimated prompt tokens
   and answer latency. Accuracy excludes errors, skipped and unfinished
   answers. Only pairs with two verdicts count toward preserved answers,
   regressions, improvements or baseline failures. A regression means the
   original passed and the optimized answer failed. Model variability can
   affect these labels. **Stop** keeps partial results after the current
   request. **Export results** saves a JSON report locally with the temperature,
   order policy and first side for each tested question. **Save optimized context**
   downloads the evaluated notes as JSON, with question references and batch
   metrics. Identical notes are stored once unless question-aware builds are
   enabled. The button appears only if nonempty notes were used. Treat datasets,
   saved contexts and reports as sensitive because they can include original excerpts.

The **Evaluation results** dashboard updates after each question. Each accuracy
bar uses that side's graded answers. Accuracy change in percentage points,
input token savings and mean answer times use only questions with
two grades. A negative saving means the optimized prompt was larger.
Token counts come from the model server when it reports them for every scored
answer, and include the short answering instructions. Otherwise they are estimates.
Select an outcome to filter question details without changing the totals.
**Skipped** means the selected history ends too early. **Unscored** in the
filter covers other incomplete pairs, including request failures.
JSON exports include these calculations under `metrics`.

### Compare strategies

On **Evaluation**, choose strategies and enter up to six distinct positive integer
budgets. Only strategies with an active input budget repeat for each value.
Check the maximum model calls before running. The estimate includes grading and
uncached builds. Each eligible question runs once per setup, including one full
transcript baseline. Comparisons use automatic memory with the settings from
**Compare**, leaving edits and batch results intact.

The plot and table use questions scored by every completed setup with scores.
Counts are measured only when available throughout that shared set. **Stop**
keeps finished setups and excludes the interrupted one. **Export comparison**
saves the questions, answers, errors and metrics as JSON.
