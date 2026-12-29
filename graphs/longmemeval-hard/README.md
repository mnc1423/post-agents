# Knowledge graphs for 24 long LongMemEval histories

Nodes and facts extracted from 24 conversation histories of about 117,000 tokens each. Building them took hours of GPU
time, so they are stored here to let you change relations, search or prompts without repeating that step.
**They contain no relations between facts yet.**

| | |
|---|---|
| Histories | 24, with 5,867 turns |
| Facts | about 25,200, each with a word-for-word quote |
| Built with | Qwen4 35B A3B (UD-Q4_K_M) on llama.cpp, nodes first and facts second for each turn |
| Source | [LongMemEval, cleaned](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned), file `longmemeval_s_cleaned.json` |

The questions were drawn at random from those that need three or more messages to answer, because plain search
finds the evidence for easier questions almost every time.

## Files

- `<question id>.json`: the graph of one history.
- `questions.json`: question, expected answer, turns that hold the evidence, and the date of every turn.

Keys inside a graph look like `<question id>|<turn>`. Turns start at 1. One turn is a user message and the reply to it,
with sessions sorted by date.

| Field | Content |
|---|---|
| `nodes` | Node names found in each turn |
| `nfacts` | Facts of each turn: `subject`, `relation`, `object`, `quote`, `turn`, `speaker` |
| `nskipped` | Facts rejected by the checks |
| `near` | Number of known nodes, and how many of them the model was shown |
| `failed_nodes` | Turns the model could not process |
| `strict` | Turns that needed the stricter retry |

## Use

Run this from the repository root:

```python
import json

graph = json.load(open('graphs/longmemeval-hard/157a136e.json'))
facts = [fact for turn in graph['nfacts'].values() for fact in turn]
print(len(facts), facts[0])
```

Save relations in a separate file and refer to facts by turn and position. The graphs then stay unchanged when the
relations are rebuilt.

## Known limits

- 13 of the 87 messages that hold evidence produced no fact from their speaker. Those details are missing from the graph.
- Three turns of `36b9f61e` failed after every retry. None of them holds evidence.
- Many facts are general knowledge from the assistant's replies, not facts about the user.
- Email addresses and phone numbers were replaced with `[email]` and `[phone]`, so a few quotes differ from the dataset.

## License

LongMemEval is by Di Wu and co-authors, under the MIT License. See [LICENSE-LongMemEval](LICENSE-LongMemEval).
