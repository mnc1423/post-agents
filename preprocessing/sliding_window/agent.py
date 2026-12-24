"""Keep a contiguous suffix of complete user/assistant turns."""
import re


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


GAP = " […] "


def excerpt(text, max_bytes):
    """Keep the start and end of text, cutting between words where possible."""
    raw = text.encode()
    if len(raw) <= max_bytes:
        return text
    half = (max_bytes - len(GAP.encode())) // 2
    if half < 1:
        return ""
    head = raw[:half].decode(errors="ignore")
    tail = raw[-half:].decode(errors="ignore")
    # Drop partial words, since a cut number or name could read as a different fact.
    # The length limit protects languages written without spaces.
    if not raw[half:half+1].isspace():
        head = re.sub(r"(?<=\s)\S{1,40}$", "", head)
    if not raw[-half-1:-half].isspace():
        tail = re.sub(r"^\S{1,40}(?=\s)", "", tail)
    return head.rstrip() + GAP + tail.lstrip()


MIN_EXCERPT = 160


def shorten(turn, max_bytes, min_bytes=MIN_EXCERPT):
    """Fit one oversized turn by omitting the middle of its longer messages."""
    space = max_bytes - len(render(dict(user="", assistant="")).encode())
    if space < min_bytes:
        return ""
    user, assistant = (len(turn[k].encode()) for k in ("user", "assistant"))
    # A short message leaves its unused half to the other one.
    user_space = max(space // 2, space - assistant)
    assistant_space = max(space - space // 2, space - user)
    return render(dict(user=excerpt(turn["user"], user_space),
                       assistant=excerpt(turn["assistant"], assistant_space)))
