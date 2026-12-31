# Strategy chooser

The chooser recommends how much of a conversation to send. It makes no model call.
Nothing uses the chooser yet. The tool does not implement `read_then_search` yet.

Use the repository's token estimate (`strategy_builder.tokens`).

```python
from strategy_builder import tokens
from strategy_chooser import choose

text = "..."  # the whole conversation as text
choice = choose(tokens(text), "Qwen4-35B-A3B", priority="saving")
print(choice["method"], choice["budget"], choice["rule"], choice["reason"])
```

The first matching row wins. Strong and small refer to measured models.

| When | Method | Conversation tokens |
|---|---|---|
| Up to 4,000 | full | All |
| Unlisted or unmeasured | search | 4,000 |
| Small | search | 4,000 |
| Strong, up to 8,000 | full | All |
| Strong, up to 22,000, accuracy (default) | full | All |
| Strong, up to 22,000, saving | read_then_search | 4,000 |
| Strong, over 22,000 | read_then_search | 4,000 |

Pass `context_window` to override the file with the server's window. The reserve
covers instructions, question, reasoning and answer. If the conversation won't fit
after that, strong models use two searches and others use one. Searches get at most
the space left. No space raises `ValueError`. An unknown window skips this check.

## Add a model

Copy an entry in [model_settings.json](../model_settings.json). Use the plain name
as the key and list file names without folders in `aliases`. Names match exactly
apart from case. Set `context_window` to the supported token count or `null` if
unknown. Set `reserve` in tokens (unlisted models use 2,000). Set `strength` to
`strong` or `small`. Keep `measured` false until tested, then record the test
settings in `measured_with` and set `measured` to true.
