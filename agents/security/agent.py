import re


def run(post, evidence, settings):
    for rule in settings["rules"]:
        message, pattern = rule["action"], rule["pattern"]
        for match in re.finditer(pattern, post):
            yield {"line": post.count("\n", 0, match.start()) + 1,
                   "action": message}
