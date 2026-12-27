# Security settings

[Framework](../../docs/review.md) · [Edit rules](config.json) · [Edit manifest](manifest.json) · [Implementation](agent.py)

Run from the project root with `python3 review.py draft.txt --agent security`.

## Rules

The `rules` array contains one object per check. The shipped rules detect private key headers, common credential formats and email addresses. An empty array disables all checks.

| Key | Type | Behavior |
|---|---|---|
| `pattern` | String | Python regular expression applied to the entire draft. Double backslashes in JSON. Use an initial `(?i)` for case-insensitive matching. |
| `action` | String | Static instruction returned with the one-based line number of each match. Keep sensitive values out of this message. |

To flag an internal publication marker, append this object to the existing array, adding a comma after the previous object.

```json
{
  "pattern": "(?i)\\binternal only\\b",
  "action": "Confirm this material is cleared for publication"
}
```

## Execution

The manifest uses the label Security and enables the agent at order 0. With `blocking` true, any match puts the draft on hold. The optional `run_on_hold` flag defaults to false. The agent reports actions without quoting matches. A clean result cannot guarantee the draft contains no secrets.
