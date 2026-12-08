"""BM25 retrieval over the clinic knowledge base.

Small, dependency-free, and deterministic, so retrieval quality can be measured
offline in CI. Swap for a vector store (Bedrock Knowledge Bases, pgvector) when
the corpus grows past a few hundred pages.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

KB_DIR = Path(__file__).resolve().parent.parent / "knowledge"

STOPWORDS = set(
    "a an and are as at be by can do does for from have how i if in is it its me my of on or our "
    "please so that the their there this to us we what when where which who will with you your".split()
)

# Patients rarely use the clinic's own words. A short synonym map closes most of that gap.
SYNONYMS = {
    "open": ["hours"], "close": ["hours"], "closed": ["hours"], "time": ["hours"],
    "cost": ["price", "prices"], "much": ["price"], "expensive": ["price"], "fee": ["price"],
    "address": ["location", "street"], "where": ["location"], "parking": ["parking"], "park": ["parking"],
    "drip": ["iv"], "infusion": ["iv"], "hydration": ["iv", "hydration"],
    "hormone": ["hormone"], "testosterone": ["hormone"], "estrogen": ["hormone"],
    "weight": ["weight"], "glp": ["weight", "medication"], "semaglutide": ["weight", "medication"],
    "cancel": ["cancellation", "cancel"], "reschedule": ["rescheduling", "cancel"], "late": ["cancellation", "fee"],
    "insurance": ["insurance"], "hsa": ["hsa"], "fsa": ["fsa"], "pay": ["payment"],
    "sauna": ["sauna", "recovery"], "red": ["red", "light"], "compression": ["compression", "recovery"],
    "first": ["new"], "new": ["new"], "intake": ["intake"], "bring": ["bring", "id"],
    "member": ["membership"], "membership": ["membership"], "subscription": ["membership"],
    "emergency": ["emergency", "911"], "chest": ["emergency"], "breathe": ["breathing", "emergency"],
    "pregnant": ["pregnant"], "athlete": ["athletes", "recovery"], "labs": ["lab"], "bloodwork": ["lab", "result"],
    "upload": ["upload", "portal"], "records": ["result", "portal"], "previous": ["another", "provider"],
}


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    out: list[str] = []
    for w in words:
        if w in STOPWORDS:
            continue
        w2 = w[:-1] if len(w) > 3 and w.endswith("s") else w
        out.append(w2)
        for syn in SYNONYMS.get(w, []) + SYNONYMS.get(w2, []):
            out.append(syn[:-1] if len(syn) > 3 and syn.endswith("s") else syn)
    return out


@dataclass
class Chunk:
    doc_id: str
    title: str
    text: str


def load_chunks(kb_dir: Path = KB_DIR) -> list[Chunk]:
    chunks = []
    for path in sorted(kb_dir.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        lines = path.read_text(encoding="utf-8").strip().splitlines()
        title = lines[0].lstrip("# ").strip()
        body = " ".join(l.strip() for l in lines[1:] if l.strip())
        chunks.append(Chunk(doc_id=path.stem, title=title, text=body))
    return chunks


class BM25Index:
    def __init__(self, chunks: list[Chunk], k1: float = 1.4, b: float = 0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        self.docs = [tokenize(c.title + " " + c.title + " " + c.text) for c in chunks]
        self.avgdl = sum(len(d) for d in self.docs) / max(len(self.docs), 1)
        self.tf = [Counter(d) for d in self.docs]
        df = Counter(t for d in self.docs for t in set(d))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def search(self, query: str, k: int = 3) -> list[tuple[Chunk, float]]:
        q = tokenize(query)
        scores = []
        for i, tf in enumerate(self.tf):
            dl = len(self.docs[i])
            s = 0.0
            for t in q:
                if t not in tf:
                    continue
                f = tf[t]
                s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            scores.append((self.chunks[i], s))
        scores.sort(key=lambda x: x[1], reverse=True)
        return [(c, s) for c, s in scores[:k] if s > 0]


_INDEX: BM25Index | None = None


def get_index() -> BM25Index:
    global _INDEX
    if _INDEX is None:
        _INDEX = BM25Index(load_chunks())
    return _INDEX
