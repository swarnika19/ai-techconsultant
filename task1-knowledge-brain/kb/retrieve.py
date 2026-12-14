"""Hybrid retrieval: BM25 keyword score + cosine vector score, combined into one relevance in [0,1]."""
import math
from collections import Counter
import numpy as np
from . import db
from .embed import embed, tokens, DIM


class Index:
    def __init__(self) -> None:
        self.dirty = True
        self.rows: list = []

    def invalidate(self) -> None:
        self.dirty = True

    def load(self) -> None:
        self.rows = db.q("SELECT id,url,title,heading,text,kind,image_url,vec FROM chunks WHERE active=1")
        self.mat = (np.vstack([np.frombuffer(r["vec"], np.float32) for r in self.rows])
                    if self.rows else np.zeros((0, DIM), np.float32))
        self.toks = [tokens(f'{r["title"]} {r["heading"]} {r["text"]}') for r in self.rows]
        n = len(self.rows)
        df: Counter = Counter()
        for t in self.toks:
            df.update(set(t))
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}
        self.avg = (sum(len(t) for t in self.toks) / n) if n else 1.0
        self.tf = [Counter(t) for t in self.toks]
        self.dirty = False

    def search(self, query: str, k: int = 6) -> list[dict]:
        if self.dirty:
            self.load()
        if not self.rows:
            return []
        qt = list(set(tokens(query)))
        cos = self.mat @ embed(query)
        out = []
        for i, r in enumerate(self.rows):
            bm = 0.0
            dl = len(self.toks[i])
            for w in qt:
                f = self.tf[i].get(w, 0)
                if f:
                    bm += self.idf.get(w, 0) * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * dl / self.avg))
            rel = 0.5 * max(float(cos[i]), 0.0) * 2 + 0.5 * (bm / (bm + 4.0))
            out.append((min(rel, 1.0), i))
        out.sort(reverse=True)
        res = []
        for rel, i in out[:k]:
            r = self.rows[i]
            res.append({"id": r["id"], "url": r["url"], "title": r["title"], "heading": r["heading"],
                        "text": r["text"], "kind": r["kind"], "image_url": r["image_url"], "relevance": round(rel, 3)})
        return res


index = Index()
