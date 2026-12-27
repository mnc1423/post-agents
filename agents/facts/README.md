# Fact check settings

[Framework](../../docs/review.md) · [Edit rules](config.json) · [Edit manifest](manifest.json) · [Implementation](agent.py)

Run from the project root with `python3 review.py draft.txt --agent facts --evidence evidence.json`. This command skips security and may print draft text.

## Claim selection

The `keywords` array contains literal words and phrases matched case-insensitively at word boundaries. The [current list](config.json) includes superlatives, common verbs and phrases such as “studies show”. Digits always trigger a check, even with an empty list.

This example replaces the entire list to focus on comparisons.

```json
{
  "keywords": ["fastest", "largest", "more than"]
}
```

## Evidence

The optional [evidence file](../../evidence.json) maps sentences to nonempty source strings. For example, the fictional draft includes this claim.

```json
{
  "We opened 3 new studios in May.": "Fictional example, May opening log"
}
```

The agent checks evidence first. It collapses whitespace and strips trailing periods, question marks and exclamation marks. Capitalization must match. A match returns an informational finding with the source. An unmatched sentence containing a keyword or digit returns `needs verification`. Other sentences produce no finding. The agent does not open or independently verify sources.

## Execution

The manifest uses the label Facts and enables the agent at order 20. With `blocking` false, unresolved claims request review. The omitted `run_on_hold` defaults to false so a security hold prevents this agent from quoting the draft.
