# Context reduction results

[Back to the README](../README.md)

Keeping 80% of the original text used about 14% fewer prompt tokens and scored 2–3 points
below the full text. Auto performed about the same as that. Accuracy fell sharply at 40%.

![Two line graphs of accuracy against prompt tokens saved. The first table below lists the values of the first graph.](keep-rate-accuracy.svg)

The values of the second graph are under [A summary with notes and lookups](#a-summary-with-notes-and-lookups).

**Short conversations.** Five synthetic conversations of 10 turns, up to about 3,000 tokens,
with 100 questions. Each question sees only the turns up to its own cutoff.

| Context | Tokens saved | Qwen3.5 9B | Gemma 4 E4B |
|---|---:|---:|---:|
| Full text | 0% | 90/98 (91.8%) | 96/100 (96.0%) |
| Auto, 85% kept on average | 12% | 88/98 (89.8%) | 94/100 (94.0%) |
| Low compression, 80% kept | 14% | 87/98 (88.8%) | 94/100 (94.0%) |
| Medium compression, 60% kept | 34% | 84/98 (85.7%) | 91/100 (91.0%) |
| High compression, 40% kept | 54% | 73/98 (74.5%) | 76/100 (76.0%) |
| Custom, 20% kept | 76% | 48/98 (49.0%) | 43/100 (43.0%) |
| Most recent 80% of text | 22% | 72/98 (73.5%) | 81/100 (81.0%) |
| Most recent 60% of text | 41% | 62/98 (63.3%) | 73/100 (73.0%) |

**Longer conversations.** The two extended demos, about 11,000 prompt tokens on average,
with 24 questions.

| Context | Tokens saved | Qwen3.5 9B | Gemma 4 E4B |
|---|---:|---:|---:|
| Full text | 0% | 21/22 | 22/24 |
| Auto, 79% kept on average | 16% | 21/22 | 22/24 |
| Low compression, 80% kept | 15% | 21/22 | 22/24 |
| Medium compression, 60% kept | 35% | 20/22 | 18/24 |
| High compression, 40% kept | 56% | 19/22 | 19/24 |
| Custom, 20% kept | 77% | 15/22 | 16/24 |
| Most recent 80% of text | 20% | 15/22 | 17/24 |
| Most recent 60% of text | 39–40% | 13/22 | 14/24 |

**LongMemEval.** 100 of the 500 questions in the cleaned
[LongMemEval](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned) `oracle` file,
sampled by question type. Unrelated chat sessions were added to bring each conversation to
14,000–16,000 estimated tokens, so these scores cannot be compared with published ones.

| Context | Tokens saved | Qwen3.5 9B | Change from full text (95% interval) |
|---|---:|---:|---:|
| Full text | 0% | 63/100 | |
| Low compression, 80% kept | 20% | 71/100 | +8 (−0.4 to +16.1) |
| Medium compression, 60% kept | 39% | 60/100 | −3 (−12.3 to +6.5) |

Neither change is large enough to rule out chance. Preference questions and 20 conversations
over 15,000 tokens were left out. Three runs that hit the 600-token answer limit count as wrong.
Gemma 4 E4B graded the answers first. Its grading had clear errors, so Claude rechecked all 60
questions with a wrong or failed verdict without seeing which context produced each answer.
The 40 questions graded correct in every context were not rechecked.

**Sweet spot search.** `sweetspot.py` on the 100 short-conversation questions, December 27, 2026, with
Qwen3.5 9B answering and Gemma 4 E4B grading. The search used 68 questions, and 30 others were kept for a
final check. Two were left out because grading failed.

| Kept | Tokens saved | Correct | Change from full text (95% interval) |
|---|---:|---:|---:|
| Full text | 0% | 86.8% | |
| 80% | 14% | 88.2% | +1.5 (−4.2 to +7.0) |
| 75% | 18% | 86.8% | 0.0 (−6.3 to +6.3) |
| 70% | 23% | 88.2% | +1.5 (−5.4 to +8.3) |
| 65% | 28% | 79.4% | −7.4 (−15.8 to +1.6) |
| 60% | 33% | 85.3% | −1.5 (−10.3 to +7.4) |
| 55% | 39% | 82.4% | −4.4 (−12.1 to +3.6) |
| 50% | 44% | 82.4% | −4.4 (−13.9 to +5.4) |
| 45% | 49% | 75.0% | −11.8 (−21.2 to −1.7) |
| 40% | 54% | 72.1% | −14.7 (−26.0 to −2.5) |

Accuracy held down to 70% kept in the search, and the loss was beyond chance from 45%. The final check did not
confirm 70% or 60%: each lost 2 of its 30 questions, a drop of 6.7 points (−16.6 to +4.1). Treat 70% as a
candidate for this model, not a proven safe rate.

**Knowledge graph and search.** Qwen3.5 9B built the graphs and answered, Gemma 4 E4B graded, December 27,
2026. The table uses the 97 of 100 short-conversation questions and 19 of 24 demo questions that every
context completed, so its scores differ slightly from the tables above.

| Context | Short: correct | Tokens saved | Change from full text (95% interval) | Demos: correct | Tokens saved |
|---|---:|---:|---:|---:|---:|
| Full text | 90.7% | 0% | | 19/19 | 0% |
| Reduced original, Auto | 88.7% | 12% | −2.1 (−6.4 to +2.4) | 19/19 | 16% |
| Reduced original, Medium | 85.6% | 34% | −5.2 (−11.8 to +1.7) | 19/19 | 35% |
| Knowledge graph, All facts without recent turns | 60.8% | 35% | −29.9 (−39.3 to −19.3) | 13/19 | 72% |
| Knowledge graph, Low | 85.6% | 11% | −5.2 (−12.9 to +2.8) | 16/19 | 43% |
| Knowledge graph, Auto | 83.5% | 57% | −7.2 (−14.9 to +0.7) | 19/19 | 77% |
| Knowledge graph, Medium | 77.3% | 64% | −13.4 (−20.6 to −5.6) | 16/19 | 76% |
| Knowledge graph, High | 64.9% | 80% | −25.8 (−34.9 to −15.6) | 14/19 | 85% |
| Last 2 turns only | 53.6% | 71% | −37.1 (−46.4 to −26.3) | 9/19 | 80% |
| Last 4 turns only | 58.8% | 47% | −32.0 (−41.8 to −20.8) | 12/19 | 67% |

The next table shows the last 2 turns plus evidence picked for each question: up to 8 facts, original
passages up to about 600 tokens, or both. Evidence was picked by shared words, by embeddings
(EmbeddingGemma 2, Q8_0) or by combining the two rankings. These contexts come from a test script and are not
in Memory lab yet.

| Evidence | Picked by | Short: correct | Tokens saved | Change from full text (95% interval) | Demos: correct | Tokens saved |
|---|---|---:|---:|---:|---:|---:|
| Facts | Words | 75.3% | 66% | −15.5 (−23.0 to −7.3) | 16/19 | 78% |
| Facts | Embeddings | 78.4% | 62% | −12.4 (−19.9 to −4.3) | 16/19 | 78% |
| Facts | Both | 79.4% | 62% | −11.3 (−18.7 to −3.5) | 16/19 | 78% |
| Passages | Words | 89.7% | 53% | −1.0 (−6.6 to +4.6) | 19/19 | 75% |
| Passages | Embeddings | 89.7% | 48% | −1.0 (−5.0 to +2.9) | 18/19 | 75% |
| Passages | Both | 89.7% | 48% | −1.0 (−6.6 to +4.6) | 19/19 | 75% |
| Facts and passages | Words | 91.8% | 49% | +1.0 (−5.2 to +7.3) | 19/19 | 74% |
| Facts and passages | Embeddings | 86.6% | 41% | −4.1 (−9.2 to +1.1) | 18/19 | 74% |
| Facts and passages | Both | 87.6% | 41% | −3.1 (−9.3 to +3.2) | 19/19 | 74% |

- Auto had the best balance of the graph levels. It is the only one that adds original passages when the
  facts look weak.
- Recent turns plus passages found by word search scored close to full text at about half the tokens or fewer,
  without a graph or a second model. Its lead over Knowledge graph Auto could still be chance
  (+6.2 points, −1.5 to +13.6).
- Embeddings found every needed turn more often: 44 of 52 questions against 37 for word matching on facts, and
  46 against 43 on passages. The answers did not clearly improve.
- Embedding one question took 27 ms (median) on a Ryzen 9 3900X CPU, and 127 facts took 4.4 seconds.
- Building a graph took 1.4–2.2 minutes per 10-turn conversation. Of about 1,020 extracted facts, 213 were
  rejected, mostly because the quote did not support them.
- Changed values were rarely recognized. Five facts in the five short conversations were marked as replaced.

These conversations are short, in English, and their questions often reuse the original wording, which favors
word search. A stronger model, longer histories or reworded questions could change the order.

What the context reduction results show:

- Auto is a safe default, not a better one. It scored within about a point of Low on both question sets and
  saved about the same. It left the whole text in place for 14 of the 100 questions, where the
  conversation was still under 1,000 tokens.
- Reducing across the conversation beat keeping only recent text. At 60% kept it used fewer
  tokens than the most recent 80% and still scored higher on both question sets.
- The percentage kept is measured in bytes. Token savings are smaller because the numbers and
  names that remain use more tokens per character.
- When needed text was removed, a model sometimes gave a wrong answer with confidence instead
  of saying the information was missing.

Limits of this test:

- Neither Auto nor 80% is confirmed to be within 3 points of full text. On the 100-question set,
  the 95% intervals for Auto run from −6.4 to +2.4 points for Qwen and from −6.2 to +2.3 for Gemma.
  For 80% they run from −6.9 to +0.9 and from −6.2 to +2.3.
- No conversation was long enough to reach Auto's context limit, so that part is untested here.
- The scoring rules were adjusted using the 24 extended demo questions, so those results may
  be optimistic. The 100-question set was not used for tuning.
- Each question ran once per context at temperature 0. Each model graded the other's answers.
  Some correct answers were marked wrong for leaving out extra detail in the reference.
- Two of the 100 questions and two of the 24 are left out for Qwen because an answer or grade
  failed in at least one context.

Measured in December 2026 with local GGUF models (Qwen3.5 9B Q4_K_M, Gemma 4 E4B UD-Q5_K_XL),
and one NVIDIA GPU with 8 GB of memory. The two tables above LongMemEval used the largest context
tested that ran without slowing down: 32,768 tokens for Qwen and 131,072 for Gemma. LongMemEval
and the sweet spot search used 20,480. The Knowledge graph and search tests used 32,768.

## RAG and knowledge graphs on LongMemEval

![Dot chart of correct answers out of 60 for six context methods. The table below lists the values.](longmemeval-methods.svg)

60 questions: 10 each of five question types and 10 with no answer in the history. Qwen4 35B-A3B (4-bit) built
the graphs. Qwen3.5 9B and Qwen4 answered.

| Context | Average tokens | Qwen3.5 9B | Qwen4 35B |
|---|---:|---:|---:|
| Full history | 15,045 | 45/60 | 59/60 |
| RAG: passages found by words and embeddings | 3,053 | 51/60 | 55/60 |
| Nodes and facts | 3,111 | 50/60 | 57/60 |
| Nodes, facts and relations | 3,110 | 46/60 | 53/60 |
| Relations, with vector node search when linking | 3,110 | 48/60 | 51/60 |
| Relations, starting from word matches | 3,111 | 51/60 | 57/60 |

- No gap between RAG and a graph method is large enough to rule out chance.
- **The histories are short.** They come from the `oracle` file, which holds only the sessions needed for each
  question, plus unrelated chat up to about 15,000 tokens. The standard histories have about 115,000 tokens.
  The needed messages were in the RAG context for about 48 of the 50 answerable questions, which left little for a
  graph to add.
- Dates are listed once at the top of the context, not beside each message. Both models sometimes used the wrong date.
- Claude graded the answers with the method names hidden. Nine Qwen3.5 9B answers hit the 800-token limit and
  count as wrong.
- Each question ran once per context at temperature 0, on December 28, 2026.

## Graph search changes, one at a time

![Dot chart of correct answers out of 60 for RAG and six steps of the graph search. The table below lists the values.](longmemeval-graph-steps.svg)

These are the same 60 questions, short histories and graphs as above. Each step keeps the ones above it, except RAG,
which uses no graph.

| Step | What changed | Qwen3.5 9B | Qwen4 35B |
|---|---|---:|---:|
| RAG | Passages found by words and embeddings | 53/60 | 56/60 |
| Graph before the changes | Facts, passages and relations, without the vague "related" links | 53/60 | 59/60 |
| + Links to messages | Nodes also point to the messages that name them | 54/60 | 56/60 |
| + Hybrid seed search | Starting facts come from words and embeddings, not embeddings alone | 54/60 | 59/60 |
| + Pruned relations | Linked facts are scored and only the best 10 stay | 54/60 | 59/60 |
| + Separate sections | Search results and linked facts each get their own space | 53/60 | 54/60 |
| + Recency | Newer items rank a little higher, unless the question asks about the past | 56/60 | 57/60 |

- The largest change is separate sections with Qwen4: five answers lost and none gained (p = 0.06). No step is
  clearly different from the one before it.
- Recency was not tested without separate sections, so its own effect is unknown.
- This run put the date beside each message. The table above listed dates once at the top, so its scores are not
  directly comparable.
- Claude graded the answers with the step names hidden. Each question ran once per step at temperature 0, on
  December 29, 2026.

## Long histories

![Dot chart of correct answers out of 66 for RAG, weighted RAG and a reasoning step. The table below lists the values.](longmemeval-long.svg)

These are all 66 answerable LongMemEval questions that need three or more messages and were not used in the tests
above. Each comes with its full standard history of about 117,000 tokens. Most ask for a count, a total or an order.

| Context | Input tokens per question | Qwen3.5 9B | Qwen4 35B | All needed messages found |
|---|---:|---:|---:|---:|
| RAG, 2,000 tokens | 3,400 | 31/66 | 39/66 | 34/66 |
| RAG, 4,000 tokens | 5,700 | 34/66 | 45/66 | 45/66 |
| Weighted RAG, 2,000 tokens | 3,400 | 35/66 | 42/66 | 50/66 |
| Weighted RAG, 4,000 tokens | 5,700 | 41/66 | 51/66 | 60/66 |
| Weighted RAG, 2,000 tokens, with a reasoning step | 9,400 in two calls | 50/66 | 46/66 | 59/66 |
| Weighted RAG, 4,000 tokens, with a list by Qwen4 | 11,600 in two calls | 52/66 | 53/66 | 60/66 |
| Weighted RAG, 4,000 tokens, with a list by Qwen3.5 9B | 11,400 in two calls | 46/66 | not tested | 60/66 |

- **Weighted RAG** ranks passages by words and embeddings, then counts the user's own passages a second time. The extra
  weight is off when the question asks what the assistant said. The last two turns are always added.
- At 4,000 tokens, weighting gained 13 answers over both models (p = 0.05). At 2,000 tokens the gain can be chance.
- In the reasoning step, Qwen4 with reasoning on reads the messages and 1,800 tokens of further ones, and writes a
  short explanation. It helped Qwen3.5 9B (22 answers gained, 7 lost). Qwen4 did better with more messages instead.
- The list replaces the explanation. A model with reasoning on reads the same messages and writes one line for each item
  that matters, `item | date | status | [t] source`, then one line with its conclusion. It was the best of six versions
  tried on these 66 questions, so it was checked on new ones (below).
- The questions were tested in two rounds of 24 and 42. Weighting was found on the first 24. On the 42 new questions
  it gained 11 answers at 4,000 tokens (p = 0.04).
- The user wrote 248 of the 249 needed messages, which suits weighting. On 396 other questions, with word search
  only, weighting raised the number with all needed messages found from 317 to 334 at 2,000 tokens.
- These questions were chosen to be hard, so the scores are lower than for the whole benchmark.
- Claude graded the answers with the method names hidden. Answers that hit the 800-token limit count as wrong. Each
  question ran once per method at temperature 0, on December 29 and 30, 2026.

### Check on 100 new questions

These were drawn at random from the 205 unused questions that need two messages. The main comparison, weighted RAG with
and without the list by Qwen4, was fixed before the answers were seen. The list by Qwen3.5 9B was added afterwards.

| Context | Input tokens per question | Qwen3.5 9B | Qwen4 35B |
|---|---:|---:|---:|
| Weighted RAG, 4,000 tokens | 5,700 | 82/100 | 96/100 |
| With a list by Qwen4 | 11,500 in two calls | 94/100 | 96/100 |
| With a list by Qwen3.5 9B | 11,400 in two calls | 88/100 | not tested |
| Qwen4 with reasoning on, in one call | 5,700 | not tested | 94/100 |

- **Use weighted RAG at 4,000 tokens with Qwen4.** It needs one call and found every needed message for 99 of the 100
  questions.
- The list by Qwen4 gained 12 answers over both models (p = 0.02), all with Qwen3.5 9B (14 gained, 2 lost). Qwen4
  gained 3 and lost 3. Qwen4 alone is about as accurate as Qwen3.5 9B with that list, at half the input tokens.
- Qwen3.5 9B gained 11 answers over all 166 questions with its own list (20 gained, 9 lost). That can be chance
  (p = 0.06). It used up its limit of 4,000 reasoning tokens on most questions.

### Three models, full history and graphs

These are the same 66 questions. Muse Glimmer 1.5 (30B, 8-bit) always reasons and ran at its low setting. Qwen4 ran with
reasoning off, and again with it on. Every version except the full history includes the last two turns on top.

| Context | Qwen3.5 9B | Qwen4 35B | Qwen4 35B, reasoning on | Muse 30B |
|---|---:|---:|---:|---:|
| Full history, about 117,000 tokens | 28/66 | 47/66 | not tested | 53/66 |
| Weighted RAG, 4,000 tokens | 41/66 | 51/66 | 48/66 | 54/66 |
| Weighted RAG + 500 tokens of graph facts | 42/66 | 46/66 | 48/66 | 56/66 |
| Facts, relations and messages, 4,000 tokens | 34/66 | 40/66 | 46/66 | 52/66 |
| Weighted RAG + an explanation of the graph by Qwen4 | 45/66 | 49/66 | not tested | 50/66 |

- **Reading the full history did not help any model.** It clearly hurt Qwen3.5 9B (8 answers gained, 21 lost, p = 0.02).
- **No version clearly beat weighted RAG.** Giving facts and relations directly clearly hurt Qwen4 with reasoning off
  (3 gained, 14 lost, p = 0.01).
- Most of that loss was gone with reasoning on, which suggests that reasoning helps a model read graph text. The
  difference can be chance (p = 0.11).

### Layered memory and larger budgets

These are the same 66 questions. Layered memory splits one token budget between a state page, short summaries of the
sessions that match the question, and weighted RAG. With "search again" the model may ask for up to two more searches.
The last two turns come on top in every version.

| Context | Qwen3.5 9B | Qwen4 35B | Qwen4 35B, reasoning on |
|---|---:|---:|---:|
| Weighted RAG, 4,000 tokens | 41/66 | 51/66 | 48/66 |
| Layered, 4,000 tokens | 38/66 | 43/66 | 51/66 |
| Weighted RAG, search again | 39/66 | 50/66 | 53/66 |
| Weighted RAG, 8,000 tokens | 34/66 | 49/66 | 50/66 |
| Layered, 8,000 tokens | 41/66 | 48/66 | 53/66 |
| Weighted RAG, 16,000 tokens | 37/66 | 46/66 | 50/66 |
| Layered, 16,000 tokens | 41/66 | 43/66 | 52/66 |

- **No version clearly beat weighted RAG at 4,000 tokens.** Two or four times the budget did not clearly help any model.
- The largest change was a loss: Qwen4 with reasoning off gained 3 answers and lost 11 with layered memory (p = 0.06).
- The models rarely asked for another search: Qwen3.5 9B on none of the 66 questions, Qwen4 on 4, and Qwen4 with
  reasoning on on 2.

### Summary, notes and layered memory on long histories

These are the same 66 questions. The summary and notes were built as in
[the shorter conversations](#a-summary-with-notes-and-lookups), with 57 notes per history on average. The reader starts
with about 4,300 tokens. The comparison with weighted RAG was fixed before the answers were seen.

| Context | Qwen3.5 9B | Qwen4 35B, reasoning on | Muse 30B |
|---|---:|---:|---:|
| Weighted RAG, 4,000 tokens | 41/66 | 48/66 | 54/66 |
| Summary and notes, with lookups | 6/66 | 45/66 | 44/66 |
| Summary and notes, no lookups | 6/66 | 11/66 | 13/66 |
| Layered, 4,000 tokens | 38/66 | 51/66 | 53/66 |
| Weighted RAG, search again | 39/66 | 53/66 | 53/66 |

- **A summary and notes cannot hold a history this long.** Without lookups, the models mostly answered that the
  information was missing.
- **Lookups recovered most of it for the strong models, at about three times the input tokens:** 17,700 per question for
  Qwen4 and 15,000 for Muse. Qwen4 was about level with weighted RAG (9 gained, 12 lost, p = 0.66). Muse was below it
  (5 gained, 15 lost, p = 0.04).
- **Qwen3.5 9B never used a lookup** and lost 35 answers without gaining any.
- **Layered memory and search again did not help Muse either.** At 8,000 and 16,000 tokens it had 53 and 55 with layered
  memory, and 50 and 54 with weighted RAG. On the 188 shorter questions it had 112 with layered memory and 120 with search
  again, against 119 with weighted RAG.
- Four of Muse's lookup answers were read from its raw output, because the server could not parse its lookup format.

### Summaries of graph nodes

These are the same 66 questions. For each graph node found for a question, Qwen4 with reasoning on wrote a short entry
from the original messages, up to the last one that added a new fact. The 2,640 entries average about 120 tokens. The
main comparison, entries with weighted RAG against weighted RAG alone, was fixed before the answers were seen. The answers
were graded without showing the model or the method.

| Context | Qwen3.5 9B | Qwen4 35B, reasoning on | Muse 30B |
|---|---:|---:|---:|
| Weighted RAG, 4,000 tokens | 41/66 | 48/66 | 54/66 |
| Node summaries only, 4,000 tokens | 28/66 | 39/66 | 40/66 |
| Node summaries + weighted RAG, 4,000 tokens in all | 45/66 | 46/66 | 53/66 |
| The same, with lookups | 39/66 | 52/66 | 53/66 |

- **Adding node summaries to weighted RAG changed nothing clear.** Over the three models they gained 23 answers and lost
  22. No single model changed clearly (p = 0.52 or higher).
- **Node summaries instead of the messages were worse** for Qwen3.5 9B (8 gained, 21 lost, p = 0.02) and Muse (3 gained,
  17 lost, p = 0.003). For Qwen4 the drop can be chance (7 gained, 16 lost, p = 0.09).
- **Lookups gave no clear gain either.** Qwen4 used them on 20 questions and rose from 46 to 52 (p = 0.15), with 9,600
  input tokens per question instead of 5,700. Qwen3.5 9B used one on a single question.
- Some grades were close calls. Judged the other way, Qwen4 would have 53 with node summaries and weighted RAG, and 57
  with lookups.
- Writing the entries took 2,640 model calls. Weighted RAG needs none.

### Is search or reading the limit?

These are the 66 hard questions and the 100 new ones together. "Only the needed messages" stands in for a perfect search.
Qwen4 with reasoning on wrote the lists from about 3,800 tokens of messages. That reading is not in the token column.

| Context | Tokens the answering model reads | Qwen3.5 9B | Qwen4 35B |
|---|---:|---:|---:|
| Weighted RAG | 4,000 | 123/166 | 147/166 |
| Only the needed messages | 450 | 138/166 | 148/166 |
| Weighted RAG + list | 4,500 | 146/166 | 149/166 |
| List only | 440 | 140/166 | 146/166 |
| List + the messages it cites | 1,150 | 143/166 | 146/166 |
| List + cited messages + a calculation in Python | 1,170 | 140/166 | 145/166 |

- **Better search would hardly help Qwen4 here.** Even with only the needed messages it gained just one answer.
- **Qwen3.5 9B has trouble combining what it finds.** It gained 15 answers with only the needed messages (p = 0.02)
  and 23 with weighted RAG and a list.
- **A list alone nearly matches the list with all messages** (9 fewer correct over both models, p = 0.08), with about a
  tenth of the tokens for the answering model.
- The Python calculation did not help.

### What did not help

These changes did not clearly beat weighted RAG at 4,000 tokens on the long histories:

- **Graph and relations.** An explanation written from graph facts scored the same as one written from messages: 94
  correct over both models. Leaving out the relations also gave 94. Weighted RAG alone had 92.
- **Longer reading.** Letting the reasoning model read 8,000 tokens instead of about 3,800 also gave 94.
- **Counting prompts.** On 42 of the questions, the current prompt had 57 correct over both models. Marking each item as
  included or excluded gave 57, stating the conditions first gave 55, and both together gave 47.
- **Reasoning in one call.** Qwen4 had 48/66 with reasoning on and 51/66 with it off.

## Changing information on StateMemBench

In [StateMemBench](https://huggingface.co/datasets/emmatliu/StateMemBench), values, plans and rules change during a
conversation. Each question has a current answer and an outdated one. These are all 322 questions from 234
conversations, about 7,900 tokens on average and 22,300 at most. Weighted RAG at 4,000 tokens used 3,500 on average,
because some conversations are shorter than that.

| Context | Qwen3.5 9B | Qwen4 35B | Qwen4 35B, reasoning on | Muse 30B |
|---|---:|---:|---:|---:|
| Full conversation | 60/322 | 169/322 | 223/322 | 285/322 |
| Weighted RAG, 4,000 tokens | 62/322 | 151/322 | 185/322 | 242/322 |

- **Use the full conversation here when it fits.** With weighted RAG, Muse gained 11 answers and lost 54, and Qwen4 with
  reasoning on gained 16 and lost 54 (both p < 0.001). With reasoning off, Qwen4 gained 24 and lost 42 (p = 0.04).
  This is the opposite of the long histories above.
- **Reasoning clearly helped Qwen4.** It gained 73 answers and lost 19 with the full conversation, and gained 50 and lost
  16 with weighted RAG (both p < 0.001). Its answers took about 280 output tokens on average, including the reasoning.
- **Reasoning explains only part of Muse's lead.** With reasoning on for both, Muse still gained 72 answers and lost 10
  with the full conversation.
- Qwen3.5 9B gave the outdated answer to about two thirds of the questions, even with the full conversation.
- Qwen4 with reasoning off graded this table, including its own answers. Muse graded the answers of Muse, Qwen3.5 9B and
  Qwen4 without reasoning too. The two agreed on 1,257 of the 1,288 Qwen answers, and both put Muse far ahead.
- Smaller budgets cost Qwen4 more. With reasoning off it had 121 correct at 1,000 tokens and 134 at 2,000. Qwen3.5 9B
  stayed between 50 and 62.

### Qwen4 at 8-bit and 4-bit

Both ran with reasoning on, with the same settings and the same judge. The last row is the 66 long LongMemEval histories.

| Context | Qwen4 35B, 4-bit | Qwen4 35B, 8-bit | Muse 30B, 8-bit |
|---|---:|---:|---:|
| Full conversation | 223/322 | 228/322 | 285/322 |
| Weighted RAG, 4,000 tokens | 185/322 | 192/322 | 242/322 |
| Long histories, weighted RAG, 4,000 tokens | 48/66 | 51/66 | 54/66 |

- **8-bit was not clearly better.** It gained 19 answers and lost 14 with the full conversation (p = 0.49), gained 17 and
  lost 10 with weighted RAG (p = 0.25), and gained 4 and lost 1 on the long histories (p = 0.38).
- **8-bit does not explain Muse's lead.** Against Qwen4 at 8-bit, Muse still gained 66 answers and lost 9 with the full
  conversation (p < 0.001).

### A state page instead of the messages

Qwen4 with reasoning off kept one page of goals, decisions, rules, current values and open tasks. It updated the page
about every 1,500 tokens and never saw the questions. Code kept the page within 1,000 tokens. All models read the same
pages. The main comparison, page and weighted RAG against weighted RAG alone, was fixed before the answers were seen.

| Context | Average tokens | Qwen3.5 9B | Qwen4 35B | Qwen4 35B, reasoning on | Muse 30B |
|---|---:|---:|---:|---:|---:|
| State page only | 740 | 119/322 | 153/322 | 154/322 | 154/322 |
| State page + weighted RAG, 4,000 tokens in all | 3,700 | 116/322 | 162/322 | 191/322 | 226/322 |
| Weighted RAG, 4,000 tokens | 3,500 | 62/322 | 151/322 | 185/322 | 242/322 |
| Full conversation | 7,900 | 60/322 | 169/322 | 223/322 | 285/322 |

- **The page nearly doubled the score of Qwen3.5 9B** (with weighted RAG: 70 answers gained, 16 lost, p < 0.001). The
  gain is on shorter conversations. On the 102 questions with more than 8,000 tokens, the page alone had 29 correct,
  weighted RAG 28 and the full conversation 26.
- **The page is the limit for stronger readers.** Qwen4 with and without reasoning and Muse all stopped at about 154. What
  is missing from the page cannot be recovered by a better reader.
- **Adding the page to weighted RAG did not clearly help stronger models.** Qwen4 gained 52 and lost 41 (p = 0.30), and
  with reasoning on gained 37 and lost 31 (p = 0.54). Muse gained 28 and lost 44 (p = 0.08).
- With reasoning on, Qwen4 and Muse stayed clearly below the full conversation (both p < 0.001).
- Token counts leave out the cost of building the page, which reads the whole conversation once.

**Pages written with reasoning on.** The same instructions, steps and limit were used again, and only the writer changed:
Qwen4 now reasoned before each update. The main comparison was page and weighted RAG with the new pages against the old.

| Context | Average tokens | Qwen3.5 9B | Qwen4 35B, reasoning on | Muse 30B |
|---|---:|---:|---:|---:|
| New page only | 860 | 144/322 | 182/322 | 183/322 |
| New page + weighted RAG, 4,000 tokens in all | 3,800 | 134/322 | 204/322 | 215/322 |

- **The page alone got better for every reader:** Qwen3.5 9B rose from 119 (p = 0.03), Qwen4 from 154 (p = 0.01) and Muse
  from 154 (p = 0.008).
- With weighted RAG, the gain over the old pages is clear only for Qwen3.5 9B (p = 0.04). It can be chance for Qwen4
  (p = 0.14), and Muse did not gain (p = 0.25).
- **Qwen4 now beats weighted RAG with the page added** (204 against 185, p = 0.03) and stays below the full conversation
  (p = 0.04).
- **Muse does better without a page:** 215 against 242 with weighted RAG alone (p = 0.005).
- Qwen4 and Muse again score the same from the page alone, so what the page leaves out is still the limit.

**Bigger pages.** 157 questions belong to conversations whose first page had hit the limit of 1,000 tokens. For these the
page was written again with reasoning on and limits of 2,000 and 4,000 tokens. The main comparison was the page with the
4,000 limit against weighted RAG at 4,000 tokens.

| Context | Average tokens | Qwen3.5 9B | Qwen4 35B, reasoning on | Muse 30B |
|---|---:|---:|---:|---:|
| Page, limit 1,000 | under 1,000 | 55/157 | 77/157 | 78/157 |
| Page, limit 2,000 | 1,900 | 64/157 | 97/157 | 102/157 |
| Page, limit 4,000 | 2,600 | 73/157 | 106/157 | 106/157 |
| Weighted RAG, 2,000 tokens | 2,000 | 32/157 | 74/157 | 79/157 |
| Weighted RAG, 4,000 tokens | 4,000 | 39/157 | 82/157 | 97/157 |
| Full conversation | not measured here | 36/157 | 119/157 | 140/157 |

- **The bigger page clearly beat weighted RAG for Qwen3.5 9B** (42 gained, 8 lost, p < 0.001) **and Qwen4** (40 gained, 16
  lost, p = 0.002), with fewer tokens. For Muse the gain can be chance (34 gained, 25 lost, p = 0.30).
- Against the page with the 1,000 limit, it gained on every model (p = 0.004 or lower). The step from 2,000 to 4,000 can
  be chance on each model.
- Qwen3.5 9B did twice as well with the page as with the full conversation. Qwen4 (p = 0.04) and Muse (p < 0.001) stayed
  below it.

**Bigger pages combined with other methods.** These are the same 157 questions and the pages with the 4,000 limit. The
reader got the page and could look things up in the original messages up to five times, or got the page and 2,000 tokens
of weighted RAG in one call. The main comparison, each combination against the page alone, was fixed before the answers
were seen. The cells show correct answers and the average input tokens per question, counting every call.

| Context | Qwen3.5 9B | Qwen4 35B, reasoning on | Muse 30B |
|---|---:|---:|---:|
| Page alone | 73/157 (2,900) | 106/157 (2,900) | 106/157 (2,800) |
| Page, with lookups | 74/157 (6,200) | 113/157 (10,400) | 114/157 (6,600) |
| Page + weighted RAG, 2,000 tokens | 67/157 (5,000) | 106/157 (5,000) | 109/157 (4,700) |

- **Adding weighted RAG to the page did not help any model:** Qwen3.5 9B gained 5 and lost 11 (p = 0.21), Qwen4 gained 8
  and lost 8, and Muse gained 12 and lost 9 (p = 0.66).
- **Lookups may help the stronger models, but it can be chance:** Qwen4 gained 11 and lost 4 (p = 0.12), Muse gained 13
  and lost 5 (p = 0.10). Qwen4 looked something up on 110 questions, Muse on 64 and Qwen3.5 9B on 25.
- **Lookups are expensive.** Qwen4 used 3.6 times the input tokens of the page alone, close to the full conversation at
  about 12,200 tokens. About half of its input was cached.
- With lookups, the page beat weighted RAG at 4,000 tokens on every model, for Muse only just (39 gained, 22 lost,
  p = 0.04).
- Muse stayed clearly below the full conversation with both combinations (p < 0.001). Qwen4 with lookups was not clearly
  below it (12 gained, 18 lost, p = 0.36).

### A summary with notes and lookups

When the recent messages pass 4,000 tokens, Qwen4 with reasoning on folds the older ones into one summary and short
notes, one per topic. The reader sees the list of notes, the summary and the latest messages. With lookups it may then
open a note, search the original messages or read some of them, up to five times. These are the 188 questions with more
than 4,000 tokens of conversation. The comparison with weighted RAG was fixed before the answers were seen.

| Context | Qwen3.5 9B | Tokens saved | Qwen4 35B, reasoning on | Tokens saved | Muse 30B | Tokens saved |
|---|---:|---:|---:|---:|---:|---:|
| Full conversation | 41/188 | 0% | 135/188 | 0% | 164/187 | 0% |
| Summary and notes, with lookups | 63/188 | 43% | 128/188 | 16% | 147/187 | 27% |
| Summary and notes, no lookups | 62/188 | 65% | 113/188 | 65% | 131/187 | 67% |
| Weighted RAG, 4,000 tokens | 44/188 | 60% | 98/188 | 60% | 119/187 | 61% |

- **With lookups it beat weighted RAG on every model.** Qwen3.5 9B gained 32 answers and lost 13 (p = 0.007), Qwen4
  gained 42 and lost 12 (p < 0.001), and Muse gained 46 and lost 18 (p < 0.001).
- **Against the full conversation it depends on the model.** Qwen3.5 9B gained 32 and lost 10 (p < 0.001). Qwen4 gained
  13 and lost 20 (p = 0.30). Muse gained 6 and lost 23 (p = 0.002).
- **Lookups helped the stronger models:** Qwen4 gained 22 and lost 7 (p = 0.008), Muse gained 24 and lost 8 (p = 0.007).
  Qwen3.5 9B used them on 31 questions and gained nothing.
- **Lookups cost tokens,** because each one sends the context again. For Qwen4 and Muse about half of those tokens were
  cached. The savings count every input token, cached or not, but not the cost of writing the summary and notes.
- One Muse question ended in a server error and is left out for Muse.

### Layered memory and search again

These are the versions from [the long histories](#layered-memory-and-larger-budgets), on the 188 questions with more than
4,000 tokens of conversation. The pages were the ones written with reasoning off. The last two turns come on top, so the
weighted RAG scores differ slightly from the tables above.

| Context | Qwen3.5 9B | Qwen4 35B | Qwen4 35B, reasoning on |
|---|---:|---:|---:|
| Weighted RAG, 4,000 tokens | 41/188 | 83/188 | 100/188 |
| Layered, 4,000 tokens | 67/188 | 96/188 | 108/188 |
| Weighted RAG, search again | 37/188 | 89/188 | 102/188 |

- **Layered memory clearly helped Qwen3.5 9B** (34 gained, 8 lost, p < 0.001). The gains of Qwen4 can be chance
  (p = 0.10 with reasoning off, p = 0.27 with it on).
- **Search again did not clearly help any model.** With reasoning on, Qwen4 used it on only 9 of the 188 questions. With a
  list of notes in front of it, the same model looked something up on 136 of them, and that helped.
- On the 102 questions with more than 8,000 tokens, layered memory at 8,000 tokens did not clearly beat weighted RAG at
  8,000 tokens on any model.

### Graph facts

12 facts were placed inside the same token budget. A first test on 40 of the shorter conversations suggested a gain, so
the same comparison was repeated on 60 new ones.

| Context | Qwen3.5 9B, first 40 | Qwen4 35B, first 40 | Qwen3.5 9B, new 60 | Qwen4 35B, new 60 |
|---|---:|---:|---:|---:|
| Weighted RAG, 1,000 tokens | 7/40 | 16/40 | 8/60 | 30/60 |
| With 12 facts | 10/40 | 20/40 | 8/60 | 24/60 |
| Weighted RAG, 2,000 tokens | 6/40 | 21/40 | 8/60 | 33/60 |
| With 12 facts | 8/40 | 27/40 | 9/60 | 34/60 |

- **The gain did not hold.** Over both models and budgets, the facts gained 15 answers on the first 40 (p = 0.10) and
  lost 4 on the new 60 (p = 0.78).
- **Facts instead of messages were clearly worse for Qwen4** on the new 60: 11 correct at both budgets.

Each question ran once per context at temperature 0, on December 30, 2026.
