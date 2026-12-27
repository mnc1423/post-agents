# Context optimization

This standalone preprocessor selects reference notes before generation. It runs locally without a second LLM call.

```python
from preprocessing.context_optimizer import optimize

result = optimize(
    "Write a picnic invitation.",
    "! Start at noon.\n\nBring snacks.\n\nBring snacks.",
    system="Be concise.",
    budget=256,
)
print(result["prompt"], result["changes"])
```

Pass the returned prompt as the user message and the original system string separately. The system message counts toward the budget. The module does not rewrite it or the request.

## Dashboard

Enable **Optimize context before generation**. Enter reference notes separated by blank lines. Prefix an essential note with `! ` to pin it. Preview shows the exact user message and changes by original paragraph number, plus estimated tokens before/after and the absolute and percentage savings. Estimates include active Behavior instructions. The preview runs on the dashboard server without contacting a model.

| Setting | Default | Effect |
|---|---|---|
| enabled | false | The dashboard ignores reference notes while off. Direct calls to optimize always run. |
| budget | 2048 | Estimated tokens for input only. Allow extra space for model formatting and output. |
| deduplicate | true | Keep the latest identical unpinned paragraph after trimming outer whitespace. |
| summarize | true | If a paragraph cannot fit, try a whole sentence with overlapping keywords. |

The optimizer reserves pinned paragraphs first. Other paragraphs compete for space by shared terms with the prompt, with newer notes winning ties. A short list of common English words is ignored. Selected notes return to their original order. Unrelated notes can remain if space permits. If required text alone exceeds the estimate, generation stops. Estimates use one token per four UTF-8 bytes rounded up. Actual token counts vary by model and language.

The dashboard loads defaults from [config.json](config.json). Save loadout stores preferences in settings.json. Notes stay out of saved settings. Selected text is sent to the chosen provider on generation. Review excerpts for lost context and use trusted notes. Optional [conversation memory](../../docs/dashboard.md#conversation-memory) adds recent turns and structured facts before lower-priority notes. No external memory service is required.
