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
node and relationship fields. Replacement marks are computed from links and
changes to single-valued properties such as cost. For `amount`, automatic replacement
requires the same subject and the same words after removing numbers. A preference
fact can supersede only an earlier preference. Rebuild from scratch by replaying
the exported turns into an empty conversation.

`context` returns the full transcript when it fits. Otherwise it prioritizes
recent turns (default 2), quoted facts (default 8), then original passages.
Budgets use the repo estimate of one token per four UTF-8 bytes rounded up.
The breakdown lists layer costs, shortened turns, selected IDs and omissions.
Passages are numbered from 1 in archive order, skipping blank blocks.

For hybrid search set `EMBEDDING_BASE_URL` and `EMBEDDING_MODEL` or pass
`embedding_base_url` and `embedding_model` to Memory. The endpoint accepts
OpenAI-compatible batches at `/v1/embeddings`. Vectors are cached across
conversations by model and prefixed text. Override `query_prefix` and
`document_prefix` for other embedding models. Use trusted endpoints since
models receive conversation content. The database stores plaintext.

## CLI

```sh
python3 agent_memory.py add --db memory.db --conversation trip transcript.txt
python3 agent_memory.py build --db memory.db --conversation trip --model my-model
python3 agent_memory.py context --db memory.db --conversation trip --question "When?" --budget 800
python3 agent_memory.py stats --db memory.db --conversation trip
python3 agent_memory.py export --db memory.db --conversation trip > trip.json
```

Supply the complete dashboard transcript on each import (file or stdin).
Use paired `Turn 1 - User` and `Turn 1 - Assistant` headings on separate
lines above each message. The dashboard parser trims outer whitespace.
A changed or shortened prefix fails before any new turns are appended.
