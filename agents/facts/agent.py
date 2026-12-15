import re


def run(post, evidence, settings):
    keywords = "|".join(map(re.escape, settings["keywords"]))
    pattern = rf"\d|\b(?:{keywords})\b" if keywords else r"\d"

    def normalize(value):
        return " ".join(value.split()).rstrip(".!?")
    verified = {normalize(claim): source for claim, source in evidence.items()
                if isinstance(source, str) and source.strip()}
    for number, line in enumerate(post.splitlines(), 1):
        for sentence in re.split(r"(?<=[.!?])\s+", line.strip()):
            if not sentence:
                continue
            claim = normalize(sentence)
            source = verified.get(claim)
            if source:
                yield {"line": number, "claim": sentence, "informational": True,
                       "status": "matches supplied evidence", "source": source}
            elif re.search(pattern, sentence, re.I):
                yield {"line": number, "claim": sentence,
                       "status": "needs verification"}
