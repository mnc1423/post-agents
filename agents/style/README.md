# Behavior agent

[Framework](../../docs/review.md) · [Profile](config.json) · [Manifest](manifest.json)

The dashboard displays Behavior. Existing CLI commands, file paths and report keys still use `style`.

## Set the assistant's behavior

Open Behavior → Edit rules. Set a persona such as “Act as a patient tutor. Give one hint at a time.” Set the question limit to 1, then apply and save. The persona is free text for a model. To use the saved profile with your own model, pass the output of this helper as its system message.

```python
from agents.style.agent import system_prompt
instructions = system_prompt()
```

The helper combines the persona, rule instructions and question limit. The dashboard sends the profile with generation requests when both the chain and Behavior are enabled.

## Review an existing response

Run `python3 review.py draft.txt --agent style` or paste a response into the dashboard. Try “Great question! I guarantee success. Which day? What time?” to see three findings.

| Setting | Effect |
|---|---|
| persona | Describes the assistant for generation. Local review cannot evaluate free-form instructions. |
| rules | Each instruction becomes model guidance and a suggested correction. Each phrases list contains literal case-insensitive triggers. An empty list makes a rule guidance-only. |
| max_questions | Counts groups of question marks across the reply. Set zero for no questions. |
| writing_checks | Off by default. Turn on for repeated words, uppercase emphasis, punctuation, fillers and sentence length. |
| fillers | Literal words or phrases to flag when writing checks are on. |
| max_words | Sentence word limit for optional writing checks. |

Phrase matching can flag quotations or miss paraphrases. It cannot judge intent. Findings report line numbers and guidance without copying draft text. This nonblocking agent runs during security holds. Keep instructions free of sensitive text.
