import re
_STOP = set("a an the and or of to in on for with is are was be it this that we i you our my can do not no".split())


def toks(s: str) -> set[str]:
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in _STOP}


def jaccard(a: str, b: str) -> float:
    x, y = toks(a), toks(b)
    return len(x & y) / len(x | y) if x and y else 0.0
