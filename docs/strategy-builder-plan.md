# Strategy builder plan

Status: approved on 2026-12-31. The [chooser](strategy-chooser.md) and the model settings (steps 2 and 3) are built, and so is read, then search
(step 4). [Strategy notes](strategy-notes.md) · [All results](results.md)

## Goal

Before each answer, the tool picks what the model should see: the full conversation, messages found by one search (weighted
RAG), or messages found by two searches ("read, then search"). It says why, and how many tokens that costs. The user can
always override it. The original messages are always kept, so a wrong choice never loses anything.

The first version is a short list of rules in code. It needs no model call to choose.

**Read, then search:** the model reads 2,000 tokens found by weighted RAG and must then write two or three follow-up
searches: rules, exceptions, later changes or more items to count. Their best new messages fill the context up to 4,000
tokens, and the model answers from that. This is two model calls, about 7,000 to 9,000 input tokens in all.

## What exists and what is missing

| Part | Today |
|---|---|
| Full conversation if it fits the budget, otherwise the last two turns and weighted RAG | In `agent_memory.py` |
| Strategy page in Memory lab, which gives each part of a text a layer | In `strategy_builder.py`. Its accuracy was never measured |
| Read, then search | In `agent_memory.py`. It scored 130 (Qwen4) and 156 (Muse) of the 188 questions below |
| Settings per model | In `model_settings.json` |
| The choice itself | In `strategy_chooser.py`. Nothing uses it yet |

The Strategy page stays as it is. The new chooser works on a whole conversation and builds on `agent_memory.py`.

## The rules

The first rule that fits is used. Rules 3 to 6 are for strong models. "Strong" means a model that was measured and gained from the second search.

| # | When | Send | Evidence |
|---|---|---|---|
| 1 | The conversation has at most 4,000 tokens | Full conversation | Already the tool's behavior |
| 2a | The model has not been measured | Weighted RAG, 4,000 tokens | Safe start, not a result |
| 2b | Small model, 4,000 to 22,000 tokens | State page alone, written by a larger model | Clear when information changes. About the same as RAG where little changes, or where one value changes |
| 2c | Small model, more than 22,000 tokens | Weighted RAG, 4,000 tokens | Read, then search did not help it (41 against 42 of 66) |
| 3 | 4,000 to 8,000 tokens | Full conversation | Two calls cost as much as sending everything here (about 7,000 tokens) |
| 4 | 8,000 to 22,000 tokens, accuracy first | Full conversation | Most correct answers when information changes, but the lead over rule 5 is not clear |
| 5 | 8,000 to 22,000 tokens, saving first | Read, then search | Under half the tokens of the full conversation |
| 6 | More than 22,000 tokens | Read, then search | Clear against weighted RAG for rules and decisions in histories of 60,000 tokens, and no loss on 66 hard questions at 117,000 |

- If the full conversation does not fit the model's context window, rule 5 applies at any length.
- If the model writes no usable search, the next messages of the first search fill the context.
- "Accuracy first" or "saving first" is one setting. The default is accuracy first.

## What the tests showed

**1. Neither length nor a changed value decides on its own.** Correct answers, full history against weighted RAG with 4,000 tokens:

| Questions from LongMemEval | Length in tokens | Qwen4 full / RAG | Muse full / RAG |
|---|---|---|---|
| 60, little changes | 15,000 | 53 / 54 | 55 / 54 |
| 72, a value changed | 15,000 | 69 / 70 | 68 / 67 |
| 72, a value changed | 30,000 | 67 / 69 | 67 / 69 |
| 72, a value changed | 60,000 | 68 / 67 | 67 / 66 |
| 72, a value changed | 117,000 | 68 / 69 | 68 / 68 |

RAG holds up at every length when the question looks up a fact. It fell behind on StateMemBench, where the answer follows
from rules, conditions and decisions that the question often does not mention. The type of question is the likely
reason, but the two benchmarks differ in other ways too.

**2. A second search closes most of that gap.**

| Correct answers | Qwen4 | Muse |
|---|---|---|
| **188 changing-information questions** | | |
| Weighted RAG, 4,000 tokens | 100 | 119 |
| Read, then search | 128 | 157 |
| Full conversation | 135 | 164 |
| **The 102 of them over 8,000 tokens** | | |
| Weighted RAG, 8,000 tokens | 57 | 70 |
| Read, then search | 60 | 82 |
| Full conversation | 66 | 86 |
| **66 hard questions on 117,000 tokens** | | |
| Weighted RAG, 4,000 tokens | 49 | 52 |
| Read, then search | 51 | 54 |

The gain over RAG with 4,000 tokens is clear on both models. Over RAG with 8,000 tokens it is clear only for Muse. For
Qwen4 a part of the gain may simply come from reading more.

**3. The small model needs the state page.** The second search did nothing for Qwen3.5 9B: 41 of 188, the same as weighted RAG and
the full conversation. On 156 questions it got 36 with read, then search and 72 with the state page. It seems to lack the
reasoning over the messages, not the messages. The page brings the reasoning of a larger model, which writes it beforehand.

| Qwen3.5 9B, correct answers | State page | Weighted RAG, 4,000 tokens | Full conversation |
|---|---|---|---|
| 157 changing-information questions | 61 to 73 (three sets of pages) | 39 | 36 |
| The same, page one update behind plus the newest messages | 63 | 39 | 36 |
| 60 questions, little changes, 15,000 tokens | 45 | 49 | 49 |
| 72 questions, one value changed, 15,000 tokens | 61 | 60 | 66 |

The differences in the last two rows are not clear. A page that is one update behind works as well as a finished one, so the
page does not have to be rewritten after every message.

These numbers are with reasoning off. With reasoning on, the 9B does much better without a page: on all 188 questions, weighted RAG
rises from 41 to 64 and read, then search from 41 to 68. That is close to the state page without reasoning (64 against 72 of 156
for read, then search, not a clear difference). The second search itself still adds nothing clear (68 against 64), and on the 66
hard questions reasoning changes little (44 against 42 for weighted RAG). The price is about 3,600 to 7,600 written tokens per question.

The page still helps on top of reasoning. On the 157 questions, the 9B with reasoning got 77 with the page written by Qwen4, 82 with the
page written by Muse and 75 with a page one update behind, against 55 with weighted RAG and 64 with read, then search. All three
are clear against weighted RAG. Against read, then search only Muse's page is (p=0.02). So small models should get both: the
page and reasoning.

**4. Strong models no longer need the page.** On 156 questions the page got 105 on both models, and read, then
search got 111 (Qwen4, not a clear difference) and 134 (Muse, clear). On histories where little changes, the page was also
the weakest method (51 and 49 of 60). The page still uses the fewest tokens per question, about 2,900.

**5. A router works, but adds little now.** The model sorts each question into "look up" or "apply rules" from the question
alone. That beat always using RAG on both models, but read, then search helps without having to sort anything. It stays a
later option for sending only rule questions to the full conversation.

**Left out on purpose:** graph facts and relations, node summaries, state pages for strong models and RAG on top of a page. The list step for
counting questions, which clearly helped Qwen3.5 9B, can come later. It needs a second model and a way to recognize such
questions.

## Open risks

- **Rules in very long histories.** The 188 changing-information questions were asked again with unrelated chat added, up to
  60,000 tokens. The added chat is about other people, so it is easier to ignore than a user's own old rules.

  | Correct answers of 188, 60,000 tokens | Qwen4 | Muse | Input tokens |
  |---|---|---|---|
  | Weighted RAG, 4,000 tokens | 98 | 106 | about 4,400 |
  | Weighted RAG, 8,000 tokens | 109 | 129 | about 8,500 |
  | Read, then search | 129 | 155 | about 6,800 |
  | Full history | 136 | 161 | about 51,000 |

  Read, then search is clearly better than both RAG budgets. Its gap to the full history is not clear on either model. On the
  72 fact questions at 117,000 tokens it matched weighted RAG (68 against 69, and 69 against 68).
- **The chains were chosen on the same questions that they are scored on here.** The final measurement needs new ones.
- **Time.** Two calls take longer than one. This was not measured.
- **Easy questions may need less.** On the 72 changed-value questions, 1,000 tokens were enough, but the 66 hard ones needed
  4,000. The budget stays at 4,000 until the tool can tell them apart.

## Steps

Each step is one change with its own tests, and is reviewed before the next.

1. **Tests of the rules.** Done.
2. **Chooser.** One function without side effects. It takes the token count, the model's settings and the accuracy or
   saving setting. It returns the method, the budget, the rule used and a one-line reason.
3. **Model settings.** A JSON file with, per model: context window, small or strong, and whether it was measured. Nothing
   in it depends on one vendor, so any model can be added.
4. **Read, then search in the memory.** Added to `agent_memory.py`. It uses the same model that answers, and records the
   searches it wrote and the messages they found, so every answer can be traced. If a call fails, it falls back to weighted RAG.
5. **State page in the memory, after the first version.** For small models. Written by a larger model as turns are added, limited to
   4,000 tokens in code, stored as plain text with the last turn it covers. Later turns are added word for word. A failed
   update keeps the old page.
6. **Memory lab.** Show the choice, the reason, the tokens and a way to override it.
7. **Final measurement**, below.

## How we know it works

The rules came from the existing results, so scoring them on the same questions proves little. The final check uses questions
that played no part in choosing the rules. The comparison is fixed before any answer is seen:

- The chooser against always sending weighted RAG at 4,000 tokens, and against always sending the full conversation.
- On Qwen3.5 9B, Qwen4 and Muse, with correct answers and all input tokens, including those for writing searches.
- **It passes if** it is clearly more accurate than always using RAG, or saves at least half the tokens of the full
  conversation and loses at most 3 points of accuracy. If it does neither, the tool keeps weighted RAG as its only default.

## Limits to know about

- The Strategy page and the sweet spot search accept at most 500 turns. The chooser must not inherit that limit.
- Dates are not stored with each message in the tool, although the benchmarks had them.
- All tests were in English and on conversations. Korean and documents are untested, so the first version covers
  conversations only.

## Decisions

Decided on 2026-12-31:

1. **Accuracy first** is the default. Saving first stays available as a setting.
2. **Strong models first.** Until the state page is built, small models get weighted RAG with 4,000 tokens instead of rule 2b.
3. **Conversations only** for now. Documents need their own tests first.
