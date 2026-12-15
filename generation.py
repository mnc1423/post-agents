"""Optional post-generation review for synchronous text generators."""


def generate(generator, *, mode="off", evidence=None):
    """Return (original text, review report or None)."""
    if mode not in ("off", "sequential", "parallel"):
        raise ValueError("Choose off, sequential or parallel")
    post = generator()
    if mode == "off":
        return post, None
    from review import review
    return post, review(post, evidence, mode=mode)
