"""Keep a contiguous suffix of complete user/assistant turns."""


def render(turn):
    return f"User: {turn['user']}\nAssistant: {turn['assistant']}"


def select(history, *, max_bytes, max_messages):
    pairs = []
    for turn in reversed(history):
        if 2 * len(pairs) + 2 > max_messages:
            break
        text = render(turn)
        cost = len(text.encode()) + (2 if pairs else 0)
        if cost > max_bytes:
            break
        pairs.append(text)
        max_bytes -= cost
    return "\n\n".join(reversed(pairs)), len(pairs)
