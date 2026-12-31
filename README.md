# Post agents

Tools for generating and reviewing posts, and for testing how much context an LLM really needs.

- **Dashboard** writes posts with a local or cloud model, then checks them with Security, Behavior and Facts agents.
- **Memory lab** shortens long conversations in different ways and measures whether a model still answers correctly.

The Python tools need Python 3.10+ and nothing else. Local models run through [llama.cpp](https://github.com/ggml-org/llama.cpp).

## Quick start

| Tool | Command | Open |
|---|---|---|
| Dashboard | `python3 dashboard.py` | http://127.0.0.1:8765 |
| Memory lab | `python3 memory_dashboard.py` | http://127.0.0.1:8768 |
| Both in [Docker](docs/docker.md) | `docker compose up -d --build` | http://127.0.0.1:8766 and http://127.0.0.1:8768 |
| Review a draft, no model needed | `python3 review.py draft.txt --evidence evidence.json` | |

Copy `.env.example` to `.env` to set up providers for Docker. Native Python reads exported environment variables.

## Memory lab

Load a conversation, choose a strategy, and compare the model's answers with those from the full text.

| Strategy | What the model sees |
|---|---|
| Reduced original | The most informative original sentences: Auto, Low, Medium, High or Custom |
| Knowledge graph | Extracted facts with quotes, plus recent turns |
| Sliding window, Dictionary summary | Recent turns, stated facts such as `City: Seoul`, or both |
| LLM and hierarchical summaries | Notes written by a local model |

- **Evaluation** runs a question set and compares strategies.
- **Find sweet spot** finds how far a conversation can be reduced before one model's answers get worse.
- **Strategy** suggests which parts of a long text to keep, reduce, store as facts or archive.

**Using local models.** Put GGUF files in `~/models` or the Hugging Face cache. Memory lab looks for
`llama-server` in the `LLAMA_SERVER` environment variable, then `~/.local/llama-b*`, then your `PATH`.

[Memory lab guide](docs/memory-lab.md)

### Results so far

![Two line graphs of accuracy against prompt tokens saved. The first compares amounts of text kept, the second compares a summary with notes, RAG and the full history.](docs/keep-rate-accuracy.svg)

The first graph:

| Context | Tokens saved | Qwen3.5 9B | Gemma 4 E4B |
|---|---:|---:|---:|
| Full text | 0% | 91.8% | 96.0% |
| Auto | 12% | 89.8% | 94.0% |
| Low, 80% kept | 14% | 88.8% | 94.0% |
| Medium, 60% kept | 34% | 85.7% | 91.0% |
| High, 40% kept | 54% | 74.5% | 76.0% |

These are correct answers on the 100 questions in [memory_benchmark](memory_benchmark/), which uses five short
synthetic conversations. Differences of a few points can be chance.

The best Knowledge graph level, Auto, scored 83.5% with Qwen and saved 57% of tokens. Recent turns plus original
passages found by word search scored 89.7% and saved 53%, but that method is not in Memory lab yet. Full text scored
90.7% on the same 97 questions. Strategy suggestions have not been measured. See
[all results and limits](docs/results.md).

The second graph uses 188 other questions, where values and plans change during conversations of 4,000 to 22,000 tokens.
A summary and notes, plus lookups in the original messages, beat RAG on all three models. Qwen3.5 9B also did better than
with the full history, Qwen4 was about level, and Muse was below it. This method comes from test scripts and is not in
Memory lab yet. See [the numbers](docs/results.md#a-summary-with-notes-and-lookups).

### RAG and knowledge graphs compared

![Dot chart of correct answers out of 60 for six context methods, with Qwen3.5 9B and Qwen4 35B.](docs/longmemeval-methods.svg)

RAG here means finding original passages by words and embeddings. The graph methods add linked facts to the same
search. No graph method clearly beat RAG, and most of these differences can be chance.

These 60 [LongMemEval](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned) questions use histories of about
15,000 tokens. The standard histories have about 115,000. Those are tested [below](#long-histories).
The RAG and graph versions come from test scripts and are not in Memory lab yet. See
[the table and limits](docs/results.md#rag-and-knowledge-graphs-on-longmemeval).

#### Long histories

![Dot chart of correct answers out of 66 for RAG, weighted RAG and a reasoning step, with Qwen3.5 9B and Qwen4 35B.](docs/longmemeval-long.svg)

These are 66 other LongMemEval questions, each with the full history of about 117,000 tokens. They are the harder ones:
the answer is spread over three or more messages. Weighted RAG searches the same way but favors the user's own
messages. The reasoning step has Qwen4 explain the messages before the other model answers.

On 100 new questions that need two messages, weighted RAG at 4,000 tokens answered 96 with Qwen4 and 82 with Qwen3.5 9B,
using about 5% of the history. A second call, where Qwen4 first lists the items that matter, raised Qwen3.5 9B to 94 but
did not help Qwen4. On the 66 harder questions, a graph did not help further. See
[the numbers and limits](docs/results.md#long-histories).

More context is not always better. Qwen3.5 9B, Qwen4 and Muse Glimmer 1.5 gained nothing from reading a full history of
117,000 tokens instead of 4,000 found by weighted RAG. When values and plans change within a shorter conversation,
Qwen4 and Muse did clearly better with the whole conversation. See
[the StateMemBench results](docs/results.md#changing-information-on-statemembench).

#### Changes to the graph search, added one at a time

![Dot chart of correct answers out of 60 for RAG and six steps of the graph search, with Qwen3.5 9B and Qwen4 35B.](docs/longmemeval-graph-steps.svg)

Each step keeps the ones above it. Hybrid seed search and pruned relations did no harm. Separate sections cost Qwen4
five answers. Recency was only tested together with separate sections. All of these gaps can be chance, and the
histories are the same short ones as above. See
[what each step does](docs/results.md#graph-search-changes-one-at-a-time).

## Documentation

| Guide | Covers |
|---|---|
| [Dashboard](docs/dashboard.md) | Providers, generation, context optimizer, conversation memory, review chain |
| [Review agents](docs/review.md) | Command line, Python API, settings, adding an agent, timings |
| [Memory lab](docs/memory-lab.md) | Strategies, evaluation, sweet spot search |
| [Strategy chooser](docs/strategy-chooser.md) | Conversation rules, token budgets and model settings |
| [Results](docs/results.md) | Accuracy measurements and how they were made |
| [Strategy notes](docs/strategy-notes.md) | What saved tokens, what helped, and when to use it |
| [Knowledge graph](docs/knowledge-graph.md) | Building a graph from files, graph API |
| [Docker](docs/docker.md) | Compose, connecting a model server, environment variables, standalone optimizer |
| [TODO](TODO.md) | Planned work |

## Privacy

Local models keep your text on your computer. Cloud providers receive your prompts and may charge for them.
Automatic checks can miss sensitive content, so review drafts before publishing. Keep the dashboards on localhost.

## Development

Run the tests with `python3 -m unittest`. Commit messages follow [CONTRIBUTING.md](CONTRIBUTING.md).
