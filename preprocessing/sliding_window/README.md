# Sliding window

Enable **Optimize context before generation → Conversation memory → Sliding window**. The selector takes the most recent complete user and assistant turns in chronological order. The defaults are 20 messages (10 turns) and 4,096 estimated tokens. The total input budget can further reduce this allowance.

The window stops when the next older pair cannot fit. If even the newest pair is too large, no recent pairs are included unless `shorten_newest` is on. That opt-in setting, used by Memory Lab, keeps the start and end of each long message and marks the gap with `[…]`. An odd message limit rounds down to complete pairs. Combine with [Dictionary summary](../dictionary_summary/README.md) to retain explicit user facts from earlier turns.

History appears as labeled text within the user message. The current request stays at the end. See [memory settings](../../docs/dashboard.md#conversation-memory).
