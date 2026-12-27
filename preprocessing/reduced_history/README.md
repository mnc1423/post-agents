# Reduced history

`reduce(history, keep)` selects whole sentences, lines and fenced blocks under a UTF-8 byte cap.
A heap ranks words and word pairs per byte. Rarer ones score higher, and each repeat halves the value.
User text, numbers, corrections and the newest turn get extra weight. Labels and separators count
toward the cap. The question is never used, so the same history works for every question.
Each selected unit keeps the preceding standalone date or time line, with both counting toward the byte cap.
