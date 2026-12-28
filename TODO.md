# Todo

## Layered conversation memory

Use separate short-term and long-term memory, kept in sync from one source.

- Short-term: recent turns, word for word (sliding window).
- Long-term: facts, preferences and decisions (knowledge graph).
- Archive: the full original conversation, searched when the graph has no good match.

Rules to keep the layers in sync:

- The raw conversation is the source of truth. The graph can always be rebuilt from it.
- A turn leaves short-term memory only after its facts are saved to long-term memory.
- The newest statement wins, and the older one is marked as replaced.

Compare it with the keep-rate results at the same token counts.

## Strategy builder

Choose a memory strategy for a new conversation without running a benchmark first.
Build in this order.

### 1. Archive search and evidence check

- Always keep the full original conversation, so a wrong choice never loses anything.
- Mark where text was removed.
- Give the model a `search_archive` tool to use when the reduced text lacks the answer.
- For names, dates and amounts, ask for a source quote and check in code that it exists.
  If it does not, retry with more text. A real quote can still be the wrong one.

### 2. Rule-based chooser

| Situation | Strategy |
|---|---|
| Fits easily, few questions expected | Full text |
| Fits, and used for many questions | Full text with prompt caching if available, otherwise Low |
| Close to the model's limit | Auto and archive search |
| Far beyond the limit | Recent turns, graph facts and archive search |
| Medical, legal or financial content | Full text or Low, with source quotes |

### 3. LLM planner

- When saving, label each part of a long conversation for recent turns, the graph, reduced
  text or the archive. A part can have more than one destination.
- When answering, choose where to look: recent turns, graph, reduced text, archive, or a
  calculator for totals and date differences.
- Check every plan in code. All turns need a destination and the total must fit the budget.
  Fall back to Auto when a plan is invalid.
- Keep the planner only if it beats the rule-based chooser at the same token count.

### Measure strategy accuracy

- Let the Evaluation page score a suggested strategy like any other context.
- Load a benchmark folder, apply each question's own turn cutoff and combine the scores.
- Compare the rules planner, a local model and an API model as planners with Auto and Low
  at the same token count.
- Test archive search on questions whose answer was left out of the prompt.

### Checks during real use

- For about 1–2% of questions, also answer from the full text and compare. Keep more text
  when the answers disagree too often.
- Watch for users repeating themselves or correcting the assistant.
- Ask for consent before storing or reviewing conversations, and let users delete them.
- Make hosted models optional, since they send conversations to an outside service.

## Find sweet spot

`sweetspot.py` does the search from the command line.
Sweet spot search is available in Memory lab. Still to do: save the rate for each model so Auto can use it.

## Recent turns and search

Add this as a Memory lab strategy: the last 2 turns plus original passages found by word search. It scored
close to full text at about half the tokens, without a graph. See [results](docs/results.md).

## Improve the knowledge graph

The [level test](docs/results.md) is the baseline for these steps. The graph should also beat recent turns and search.

1. Build the graph with a stronger model. Keep the same model answering the same 100
   questions, so only the quality of the facts changes.
2. Replace old values when they change. Only `is`, `scheduled_for` and `located_at` do this
   now. Use a short fixed list of relation names, merge similar ones such as `cost`, `amount`
   and `total_amount`, and keep subject names consistent.
3. If facts are still missing, retry rejected facts once with an exact quote, then check
   sentences with numbers, dates or names that no fact covers.
4. Add the best matching original sentences when the facts do not cover a question.
5. Match facts to questions by meaning, not only by shared words. Embeddings found more of the needed turns but did
   not clearly improve answers. Test them again on long histories and reworded questions.
6. Make Auto the default level instead of All facts.

### Build the graph in steps

Today one request per chunk returns complete facts, and nodes are only the names used in them. Names drift
between requests, and links between distant turns are lost. Test two versions with the same model:

- **Nodes first.** For each new turn, find nodes and reuse existing names. Then write facts from the new turn, using
  the node list, a fixed list of relations and the 2 turns before it. Keep numbers and dates as values, not nodes.
- **Facts first.** Keep the finished facts and quotes unchanged. Group names that mean the same thing, then link the
  facts: replaces, because, or related. A wrong link can be dropped without losing a fact.

Then replace old values when the same node and relation get a new one, and look again at nodes without facts.
Add nodes turn by turn, so a question never uses facts from later turns. Check for different things merged under
one name. Compare accuracy, tokens, replaced values and build time with the one-request graph from the same model.

### Node vectors

Facts and passages can already be searched by meaning in the test scripts. Nodes have no vectors of their own.

- **Building.** For each new node, find the 10–20 most similar existing nodes and show only those to the model, which
  decides whether one is the same. Never merge on similarity alone: "Dublin training" and "Toronto training" are
  close but different. This keeps requests short when a graph has thousands of nodes.
- **Answering.** Compare the question with the nodes, start from the closest ones and follow their links to facts and
  passages. Embed the name with its main facts, because a name alone says little.

Test answering first, since it reuses finished graphs. Do it only if graph links improve the answers.

Rerun the 100 questions after each step and keep only the changes that help. Full text already scores about 91%, so
also use harder questions: long histories, reworded questions, Korean, and facts that change several times.
