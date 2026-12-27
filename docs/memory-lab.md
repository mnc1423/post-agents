# Memory lab

[Back to the README](../README.md)

Run `python3 memory_dashboard.py` and open [Memory lab](http://127.0.0.1:8768).
Choose a file under **Downloaded GGUF**, set **Context size** in tokens (512 to 1,048,576, default 4,096), and click **Load model**. **Refresh** rescans the Hugging Face hub cache and `~/models` and shows the active model's context size. Loading another file or changing the active model's context size restarts the dashboard-managed server. **Cancel** stops a model that is still loading. **Unload model**, Ctrl+C, or closing the dashboard terminal releases the server. Closing a browser tab keeps it running.

Larger contexts need more memory, and a load can fail if there isn't enough. Going beyond the model's trained context can hurt quality. The launcher uses port 1234. It takes `llama-server` from the `LLAMA_SERVER` environment variable (full path), then the newest `~/.local/llama-b*` folder, then your `PATH`. If a separate server is already running, use **Local model** to select one of its models or stop that server before loading a file. Custom endpoints support external servers only.

Select Atlas Billing, Harbor Lights, Prose corrections, Harbor Lights (extended), or Production migration
from the **Conversation demo** menu, or load a UTF-8 text file with
alternating `Turn 01 — User` and `Turn 01 — Agent` headings on separate lines.
Choose the last turn to include and enter a question. The original uses all
pairs through that turn. The optimized version uses the selected memory settings.
**Reduced original** measures the share kept in UTF-8 bytes, including speaker labels.
Each selected unit keeps the preceding standalone date or time line, with both counting toward the byte cap.

| Compression | Original kept |
| --- | --- |
| Auto | Varies with repetition and available context |
| Low (default) | 80% |
| Medium | 60% |
| High | 40%, with many details potentially lost |
| Custom | 1–100% |

Auto targets 85% of the weighted information in words and adjacent word pairs.
Repeated occurrences contribute progressively less. Ordinary conversations land near
80% kept. Auto mainly helps repetitive ones. It keeps conversations under 1,000
estimated tokens whole, and also keeps the original if removal saves less than 5%.
When the model's context size is known, Auto also fits the text to it, leaving 512 tokens
for the question and reply, or half the context if that is less.

Fixed percentages are upper bounds.
It removes whole sentences or lines across the conversation. It favors uncommon details,
numbers and corrections. The actual percentage can be lower when a sentence cannot fit.
All questions reuse the same text. At 100% both prompts match. Changing earlier text
can invalidate a provider’s prompt cache.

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

## Building memory with a local model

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
them. All facts excludes recent turns kept verbatim from extraction.

**Knowledge graph compression** is experimental. Auto had the best balance of accuracy and tokens in our
[tests](results.md), but every level scored below the full text on short conversations.
All facts keeps the existing settings. The other levels build the graph from
every selected turn once. Changing the question or compression reuses that graph.
Facts from turns shown in full are omitted from the notes.

| Compression | Evidence | Latest turns in full |
| --- | --- | --- |
| All facts (default) | Merged notes, including earlier values | Your verbatim setting |
| Auto | Question matches with quotes and linked facts. If evidence is weak, search up to three original passages. | 2 |
| Low | All current facts with quotes | 4 |
| Medium | Question matches and linked facts with quotes | 2 |
| High | Up to eight best matches without quotes | 1 |
| Custom | Best matches within a total token limit, with optional quotes | 0–50 |

Auto, Medium, High and Custom select facts for each question. They show replaced
values only for questions about earlier values or changes. Only Auto searches
earlier text for facts extraction missed. Custom reserves room for recent turns
first. Increase the limit if those turns alone exceed it. Edited notes are sent
as written for every question.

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

## Running all follow-up questions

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

## Batch accuracy in Memory Lab

1. On **Compare**, select the transcript, cutoff, memory mode and local model.
   Open [Evaluation](http://127.0.0.1:8768/#evaluate) from the header.
   Switching pages keeps the selected context version and results in memory.
   Reloading starts a new session with the default demo.
2. Choose **Generate questions** for 1–20 new questions from the original
   context. The dashboard reports dropped items and short batches. If at least one
   question is valid, the retained questions replace the current set. Quote matching
   ignores whitespace differences and preserves the source passage. Review the
   reference answers before testing. Save and reload JSON to compare settings
   on the same questions. Custom sets accept up to 500 entries such as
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

## Compare strategies

On **Evaluation**, choose strategies and enter up to six distinct positive integer
budgets. Only strategies with an active input budget repeat for each value.
Check the maximum model calls before running. The estimate includes grading and
uncached builds. Each eligible question runs once per setup, including one full
transcript baseline. Comparisons use automatic memory with the settings from
**Compare**, leaving edits and batch results intact.

For **Reduced original**, enter one to six distinct entries such as `auto, 80, 60, 40`.
Use `auto` once at most and whole percentages from 1 to 99. Auto reports its actual
percentage and accuracy change separately from the fixed-rate verdict.
The full transcript supplies 100%. Each rate runs once across the question set.
**vs full** shows the accuracy change in percentage points and a paired 95% Agresti–Min interval.
Lost and gained count questions where only one side was correct. Questions from one
conversation are not fully independent, so the interval can be optimistic.

Change **Allowed accuracy drop** to update the verdict without running models again.
Observed uses the measured change. Confirmed uses the lower end of the interval.
The lowest qualifying rate must also pass at every higher tested rate.

The plot and table use questions scored by every completed setup with scores.
Counts are measured only when available throughout that shared set. **Stop**
keeps finished setups and excludes the interrupted one. **Export comparison**
saves the questions, answers, errors and metrics as JSON.

## Suggest a strategy

Open **Strategy** to use the conversation through the turn selected in Compare,
paste text or open a text or Markdown file. Set the prompt budget and choose
**Suggest strategy**. Inspect each part, split or merge it and edit its layers.
These plans are suggestions. Their accuracy has not been measured.

- **Recent** sends the original wording.
- **Graph** stores extracted facts with turn numbers and supporting quotes.
  The prompt uses compact facts. Extraction needs a conversation and a selected
  local model. Otherwise the builder uses Reduced and shows a warning.
- **Reduced** selects whole sentences across the assigned text within the remaining budget.
- **Archive** always keeps every original block for keyword search. Archive-only
  parts leave a location marker in the prompt.

Rules run without a model. A local planner uses the selected model. Choosing
Claude, Gemini or an OpenAI-compatible API sends the entire selected text to
that provider in batches. The page keeps entered keys in memory and excludes
them from JSON exports. **Build layers** shows the stored material and the final
prompt with estimated token counts. Export includes the full archive.

## Find the sweet spot

`sweetspot.py` finds how far a conversation can be reduced before a model's answers get worse.

In Memory lab, open **Evaluation → Find sweet spot** and select a downloaded model and grader.
Start a quick look, review the time estimate, then decide whether to run the detailed search.
Choose **Use N% in Compare** to apply the best value. Repeating a setup resumes saved answers in `sweetspot-results/`.

For the command line, stop any model loaded in Memory lab first, then run:

```bash
python3 sweetspot.py --data memory_benchmark --model Qwen3.5-9B-Q4_K_M --grader E4B-it-UD-Q5
```

For a local model, any part of the file name that matches only one downloaded model works.

1. **Quick look.** It asks about 40 questions with the full text and with 80, 60, 40 and 20% kept,
   prints the range where accuracy starts to fall, and estimates the time for the full search.
2. **It asks before continuing.** Answer `n` to stop. The same command with `--continue` resumes later.
3. **Detailed search.** It tests that range in 5% steps with more questions and reports where accuracy
   starts to fall, the lowest rate within the allowed drop, and the best value.
4. **Final check.** It tests the chosen rates on the 30% of questions the search never used.

Best value is the percentage of tokens saved minus 5 for every accuracy point lost. Change the 5 with
`--point-worth`, and the allowed drop of 3 points with `--margin`.

`--data` is a folder with `answers.jsonl` and one `<conversation_id>.txt` per conversation in the demo
format. Each line of `answers.jsonl` needs `id`, `conversation_id`, `as_of_turn`, `question` and `answer`.
Without `--data` it uses the 24 demo questions, which are too few for a reliable result.
Use 100 or more questions, and a grader that is not the model being tested.

Use `--running` for the model already loaded on the local endpoint, or `--provider api`, `gemini` or
`claude` with the key in the environment. Cloud providers receive the conversations and may charge
for every question. Results, including the answers, are saved in `sweetspot-results.json`.

**Answer limit (tokens)** defaults to 1,000 and accepts whole numbers from 1 to 32,768 for Compare answers, Run all questions and Compare strategies. An answer that reaches the limit counts as an error and the batch continues.
