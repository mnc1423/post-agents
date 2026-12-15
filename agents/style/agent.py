import json
import re
from pathlib import Path


def system_prompt(settings=None):
    """Build optional model instructions from the same profile used for review."""
    if settings is None:
        settings = json.loads(Path(__file__).with_name("config.json").read_text())
    return "\n".join([settings["persona"], *(rule["instruction"] for rule in settings["rules"]),
                      f"Maximum questions per reply = {settings['max_questions']}."])


def run(post, evidence, settings):
    questions = 0
    for number, line in enumerate(post.splitlines(), 1):
        for rule in settings["rules"]:
            if any(re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", line, re.I)
                   for phrase in rule["phrases"]):
                yield {"line": number, "action": rule["instruction"]}
        previous = questions
        questions += len(re.findall(r"[?？]+", line))
        if previous <= settings["max_questions"] < questions:
            yield {"line": number, "action": f"Reduce follow-up questions (limit {settings['max_questions']})."}

    if settings["writing_checks"]:
        yield from writing(post, settings)


def writing(post, settings):
    limit = settings["max_words"]
    fillers = "|".join(map(re.escape, settings["fillers"]))
    for number, line in enumerate(post.splitlines(), 1):
        checks = [
            (r"!!+", "Use one exclamation mark"),
            (r"\b[A-Z]{5,}\b", "Check whether all caps are needed"),
            (r"(?i)\b(\w+)\s+\1\b", "Remove the repeated word"),
            (rf"(?i)\b(?:{fillers})\b" if fillers else r"(?!)", "Consider cutting the filler word"),
        ]
        for pattern, action in checks:
            if re.search(pattern, line):
                yield {"line": number, "action": action}
        if any(len(s.split()) > limit for s in re.split(r"[.!?]+", line)):
            yield {"line": number, "action": f"Split the sentence over {limit} words"}
