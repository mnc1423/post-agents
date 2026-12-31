# Agent memory

Each named conversation has an append-only SQLite archive. Add turns before building.
The archive and word search work offline, including after a failed build.

```python
from agent_memory import Memory

with Memory("memory.db", "trip") as memory:
    memory.add_turn("The ferry leaves at noon.", "Got it.")
    stats = memory.build({"provider": "local", "model": "my-model"})
    text, info = memory.context("When is the ferry?", budget=800)
```

`build` runs extraction followed by relations. It skips completed extractions even
when the model changes. Check `stats()["failed"]` and repeat the build to retry.
A recovered step can cause later relations to run again. `relate(options, depth=2,
node_search="both")` changes only the relation pass. Depth 0 starts at touched
nodes, depths 1–3 follow object mentions and earlier links. The default is
`graph` at depth 1. `vector` and `both` fall back to graph and word search offline.

Fact IDs are `turn.ordinal`. `graph()` includes facts, links and the dashboard's
node and relationship fields. When reading facts, memory checks links and changes
to single-valued properties such as cost. Repeating a value leaves it current
until the first real change, even across several repeats. An assistant statement
never replaces a user's statement. The graph omits rejected replacement links,
but the stored links stay intact. For `amount`, automatic replacement
requires the same subject and the same words after removing numbers. A preference
fact can supersede only an earlier preference. Rebuild from scratch by replaying
the exported turns into an empty conversation.

`context` returns the full transcript when it fits. Otherwise it keeps
the last two turns by default and searches older passages. Word matches
(BM25) and vector similarity have equal weight when embeddings are available.
It takes the highest-ranked passages that fit and prints them in archive order.

By default, `user_first='auto'` gives the user's messages extra weight.
It turns this off for questions about what the assistant said. Otherwise,
the user's messages can crowd out the assistant's answers. The rule only
recognises English phrases such as “you”, “your”, “remind me” and “last chat”.
Pass `user_first=True` or `False` to force it on or off. The breakdown reports
`user_first` as false for a full transcript.

Graph retrieval is experimental and off by default (`facts=0`). Set `facts`
to a positive limit to include quoted facts after recent turns and use
their source passages as another ranking signal.

Budgets use the repo estimate of one token per four UTF-8 bytes rounded up.
The breakdown lists layer costs, shortened turns, selected IDs and omissions.
Passages are numbered from 1 in archive order, skipping blank blocks.

For hybrid search set `EMBEDDING_BASE_URL` and `EMBEDDING_MODEL` or pass
`embedding_base_url` and `embedding_model` to Memory. The endpoint accepts
OpenAI-compatible batches at `/v1/embeddings`. Vectors are cached across
conversations by model and prefixed text. Override `query_prefix` and
`document_prefix` for other embedding models. Use trusted endpoints since
models receive conversation content. The database stores plaintext.

## Read, then search

For a long conversation, one extra model call suggests follow-up searches.
A cloud provider then receives the first read's recent turns and passages.
The caller uses the returned text to answer the question.

```python
with Memory("memory.db", "trip") as memory:
    text, info = memory.read_then_search("When is the ferry?", {"provider": "local", "model": "my-model"})
```

## CLI

```sh
python3 agent_memory.py add --db memory.db --conversation trip transcript.txt
python3 agent_memory.py build --db memory.db --conversation trip --model my-model
python3 agent_memory.py context --db memory.db --conversation trip --question "When?" --budget 800
python3 agent_memory.py stats --db memory.db --conversation trip
python3 agent_memory.py export --db memory.db --conversation trip > trip.json
```

The `context` defaults are `--budget 5000`, `--recent 2`, `--facts 0` and
`--user-first auto`. Use `--user-first on` or `--user-first off` to override the rule.

Supply the complete dashboard transcript on each import (file or stdin).
Use paired `Turn 1 - User` and `Turn 1 - Assistant` headings on separate
lines above each message. The dashboard parser trims outer whitespace.
A changed or shortened prefix fails before any new turns are appended.
