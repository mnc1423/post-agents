# Knowledge graph from files

[Back to the README](../README.md)

[The graph builder](../knowledge_graph.py) produces a JSON snapshot from the files you supply. It currently supports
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

## Conversation graph API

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
