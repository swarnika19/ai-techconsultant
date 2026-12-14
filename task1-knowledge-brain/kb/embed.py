"""Embeddings. Default backend = local hashed lexical vectors (unigrams + bigrams, signed hashing).
It needs no extra API key and is deterministic. Swap `embed()` for a neural embedding model in production
(keep DIM and the numpy float32 contract) - Anthropic does not offer an embeddings endpoint."""
import hashlib
import re
import numpy as np

DIM = 1024
_tok = re.compile(r"[a-z0-9]+")
STOP = set("a an the and or of to in on for with is are was be it this that how do does i my me can you we your what when where why which if at by from as not no".split())


def tokens(text: str) -> list[str]:
    out = []
    for w in _tok.findall(text.lower()):
        if w in STOP:
            continue
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def embed(text: str) -> np.ndarray:
    ws = tokens(text)
    feats = ws + [a + "_" + b for a, b in zip(ws, ws[1:])]
    v = np.zeros(DIM, np.float32)
    for f in feats:
        h = int(hashlib.md5(f.encode()).hexdigest(), 16)
        v[h % DIM] += 1.0 if (h >> 40) & 1 else -1.0
    n = np.linalg.norm(v)
    return v / n if n else v
