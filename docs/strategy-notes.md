# Strategy notes

[Back to the README](../README.md) · [All results and limits](results.md)

What saved tokens, what helped a model remember, and what did not. The strategy builder should start from these notes
when it gets a conversation or document. Update them after each test.

**How sure**

- **Clear:** the difference is unlikely to be chance (p < 0.05), or it was seen on several question sets.
- **Hint:** it points one way, but can be chance.
- **Idea:** follows from how the method works, but is not measured yet.

## Choose by situation

| Situation | Use | Why | How sure |
|---|---|---|---|
| Very long history (about 117,000 tokens) | Last two turns + weighted RAG, 4,000 tokens | As good as or better than the full history on three models, with about 5% of the tokens | Clear |
| Values, plans or rules change, up to about 20,000 tokens, strong model | Full conversation, reasoning on | Of 322: Muse 285 against 242 with RAG, Qwen4 with reasoning 223 against 185 | Clear |
| Same, but tokens must be saved, strong model | Summary and notes with lookups | Of 188: Qwen4 128 against 98 with RAG, Muse 147 against 119. Saves 16% and 27% of the full conversation | Clear |
| Same, with one call and few tokens, Qwen4 | A state page with a limit of 4,000 tokens (2,600 used), written with reasoning on | 106 of 157, against 82 with RAG and 119 with the full conversation. For Muse 106 against 97 with RAG, which can be chance | Clear for Qwen4 |
| Same, another option with one call | Summary and notes, no lookups | Saves about 65%. Of 188: Qwen4 113 against 98 with RAG (p = 0.049), Muse 131 against 119 (p = 0.16) | Hint |
| Same, with Qwen3.5 9B | A state page or a summary with notes, written by Qwen4 | Page: 144 of 322 with about 860 tokens, against 62 with RAG. With a limit of 4,000 tokens on longer conversations: 73 of 157, against 39 with RAG and 36 with the full conversation | Clear |
| Small model must count, total or order things from several messages | Weighted RAG + a list written by a stronger model | Qwen3.5 9B went from 123 to 146 of 166 | Clear |
| Same, with a strong model | Weighted RAG only | The list added 2 of 166 for Qwen4 | Clear |
| Many follow-up questions on the same messages | Keep the list and send only the list | 440 tokens instead of 4,500, with 9 fewer correct over two models | Hint |
| Short text that must stay complete | Auto reduction | Saves about 12%, with accuracy within about 2 points | Hint |
| Many questions on one conversation, provider supports caching | Full conversation in a fixed order | Only new text is paid at full price | Idea |

## Where each part of the context goes

| Part | Treatment | How sure |
|---|---|---|
| Last two turns | Always word for word | Used in every long-history test, not tested alone |
| The user's own older messages | Keep, search, and count twice when ranking | Clear at 4,000 tokens on new questions |
| The assistant's older messages | Keep and search. Do not count the user twice if the question is about what the assistant said | Hint |
| Dates | Beside each message, not in one list at the top | Hint |
| Changed values, rules and decisions | Send the messages themselves. A state page of up to 1,000 tokens left too much out for Qwen4 and Muse | Clear |
| Everything else | Archive. Never delete the original | Rule of the tool |
| Graph facts | Leave out by default. 12 facts gained 15 answers on 40 conversations, then lost 4 on 60 new ones. Never use them instead of the messages | Clear for replacing messages with Qwen4 |
| Graph relations | Leave out of the answer context | Clear for Qwen4 with reasoning off |

## Choose by model

- Settings belong to a model, not to the whole tool. The same context helped one model and hurt another.
- **Small model (Qwen3.5 9B):** its limit is combining evidence. Give it less text, and a list or state page written by
  a stronger model.
- **Qwen4 35B:** turn reasoning on when information changes (223 against 169 of 322 with the full conversation). Leave
  it off for long histories with weighted RAG, where it did not help (48 against 51 of 66). With reasoning off, its
  limit is using what it has, not finding it. On the 66 hard questions, 10 of its 15 mistakes had every needed message
  in the context.
- **Muse 30B, always reasons:** copes with graph text and gains most from a full conversation.
- A new model starts with weighted RAG at 4,000 tokens until it has been measured.

## Rules for building the context

- Let the model that writes summaries and pages reason first. The page alone rose from 119 to 144 of 322 for Qwen3.5 9B,
  and from 154 to about 182 for Qwen4 and Muse. The cost is paid once per update, not per question. (Clear)
- Offer lookups together with a list of what is there. With a list of notes, Qwen4 used lookups on 136 of 188 questions
  and gained. With plain RAG and the option to search again, it did so on 9 and did not gain. That the list is the reason
  is not tested alone. (Hint)
- Allow a state page up to 4,000 tokens. With a limit of 1,000 it lost 18 to 29 of 157 answers. (Clear)
- Send the bigger state page alone first. Lookups on top gave Qwen4 113 against 106 of 157 and Muse 114 against 106, at
  3.6 and 2.4 times the input tokens. Leave them out for Qwen3.5 9B, which went from 73 to 74. (Hint)
- Enforce token limits in code. Asked to shorten a long page, Qwen4 copied it back at three times the limit.
- Let the model score lines and let the code choose. This keeps the original words. Asked to rank line numbers, the
  model mostly listed them in order.
- Check a "replaced" mark before trusting it. Many only reworded the same value.
- For caching, put what never changes first: instructions, then the state page and summaries, then found messages,
  then the question. Add later search results at the end. (Idea)
- Count every call, including the ones that build lists, pages and graphs.

## Did not help

| Tried | Result |
|---|---|
| State page alone for strong models | About 182 of 322 for both Qwen4 with reasoning on and Muse, so the page is the limit. Both do better with the full conversation (223 and 285) |
| State page added to RAG, for Muse | 215 of 322 against 242 with RAG alone. Qwen4 with reasoning on did gain: 204 against 185 |
| 2,000 tokens of RAG added to a state page of up to 4,000 tokens | 67, 106 and 109 of 157, against 73, 106 and 106 with the page alone, at 1.7 times the input tokens |
| 8,000 or 16,000 tokens instead of 4,000 on long histories | No clear gain on any model, with weighted RAG or layered memory |
| Page, session summaries and RAG in one budget, on long histories | No clear gain, and 43 against 51 of 66 for Qwen4 with reasoning off. It did help Qwen3.5 9B when information changes: 67 against 41 of 188 |
| Summary and notes instead of RAG on histories of 117,000 tokens | Without lookups 6 to 13 of 66. With lookups 45 for Qwen4 and 44 for Muse, against 48 and 54 with RAG, at three times the tokens. Qwen3.5 9B never looks things up |
| Summaries of graph nodes, on long histories | Added to RAG: 45, 46 and 53 of 66, against 41, 48 and 54 with RAG alone. Instead of the messages: 28, 39 and 40. They took 2,640 model calls to write |
| Letting the model search again after plain RAG, as in a ReAct loop | No clear gain. The models rarely asked, or asked without gaining |
| Qwen4 at 8-bit instead of 4-bit | 228 against 223 of 322, and 51 against 48 of 66. Both can be chance |
| Relations or an explanation of the graph, on top of weighted RAG | No clear gain on any model |
| 8,000 tokens instead of 3,800 for the model that writes the explanation | Same score |
| A calculation in Python after the list | Same or slightly worse |
| Prompts that mark each item as included or excluded | Same or worse |
| Keeping 40% of a text | 15 to 20 points lower |
| Keeping only the most recent text | Worse than reducing the whole conversation |

## Not settled yet

| Question | Test |
|---|---|
| Does a larger state page also hold up on histories of 117,000 tokens? | Not planned |
| Do node summaries help more when duplicate nodes are merged first? | Planned |
| At what length should the tool switch from full text to RAG? | Not planned. Nothing between about 22,000 and 117,000 tokens has been tested |
