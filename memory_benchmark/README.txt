SYNTHETIC MEMORY BENCHMARK
Five independent fictional conversations, 10 user/agent turns each, with 100 evaluation questions.

Files: five conversation transcripts (.txt), questions.jsonl (model-facing prompts), answers.jsonl (reference answers and evidence), questions_and_answers.txt (human-readable key).

Evaluation protocol: For each question, expose only the named conversation through the end of as_of_turn, including that turn's agent message. Never expose subsequent turns, the answer file, or evaluation metadata beyond what your implementation requires. For an independent test, reset state or replay the prefix without earlier evaluation questions; otherwise those questions can alter memory. Long = designed to recall an older fact, typically at least four turns back; short = recent information; cross = combine facts or calculate across turns. Labels are heuristic, not a measured model difficulty or token-distance guarantee. Some older information is naturally repeated later in conversation, so these tests do not isolate retrieval from recency in every case. Questions and answers are manually authored synthetic data, not an externally validated benchmark.

For scoring, accept semantically equivalent answers, and distinguish current vs superseded decisions and unknown vs confirmed facts. Evidence turn numbers refer to paired user/agent turns.
