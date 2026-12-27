# Dictionary summary

Enable **Optimize context before generation → Conversation memory → Dictionary summary**. Each successful generation with memory active adds a turn unless the review decision is hold. In the prompt, put each fact on its own line.

```text
Project: Atlas
Language = Korean
```

The selector scans user messages for whole lines with a colon or equals sign. Names are case-insensitive and up to 64 characters. Values are up to 500 characters. Newer values replace earlier ones. Keys updated in the recent window are omitted from the older dictionary. Assistant statements never create dictionary entries.

The default cap is 1,024 estimated tokens. Newer entries get priority and values stay intact. This is rule-based extraction, so check the preview for unintended matches such as URLs. Corrections written as prose are not detected. The opt-in `cite_turns` setting, used by Memory Lab, adds the source turn to each fact. Avoid secrets. Clear history to forget facts. See [memory settings](../../docs/dashboard.md#conversation-memory).
