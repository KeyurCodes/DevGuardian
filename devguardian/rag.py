"""Retrieval over Markdown runbooks.

Runbooks are split into sections by heading and indexed with BM25. BM25 is
dependency-free and works well on runbooks, which are full of exact identifiers
(error codes, service names, metric names) that dense embeddings tend to blur.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

_TOKEN = re.compile(r"[a-z0-9_]+")
_STOP = set("a an and are as at be by for from has in is it of on or that the to was were will with this".split())


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP and len(t) > 1]


@dataclass
class Chunk:
    source: str
    title: str
    text: str

    @property
    def id(self) -> str:
        return f"{self.source}#{self.title}"


def chunk_markdown(path: Path) -> list[Chunk]:
    text = path.read_text(encoding="utf-8")
    doc_title = path.stem
    chunks: list[Chunk] = []
    current_title, buf = doc_title, []
    for line in text.splitlines():
        if line.startswith("#"):
            if any(l.strip() for l in buf):
                chunks.append(Chunk(path.name, current_title, "\n".join(buf).strip()))
            heading = line.lstrip("#").strip()
            current_title = heading if line.startswith("# ") else f"{doc_title} > {heading}"
            if line.startswith("# "):
                doc_title = heading
            buf = []
        else:
            buf.append(line)
    if any(l.strip() for l in buf):
        chunks.append(Chunk(path.name, current_title, "\n".join(buf).strip()))
    return chunks


class RunbookIndex:
    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        self.docs = [tokenize(c.title + " " + c.text) for c in chunks]
        self.tf = [Counter(d) for d in self.docs]
        self.avgdl = sum(map(len, self.docs)) / max(len(self.docs), 1)
        df: Counter = Counter()
        for d in self.docs:
            df.update(set(d))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    @classmethod
    def from_dir(cls, directory: str | Path) -> "RunbookIndex":
        chunks: list[Chunk] = []
        for p in sorted(Path(directory).rglob("*.md")):
            chunks.extend(chunk_markdown(p))
        return cls(chunks)

    def search(self, query: str, k: int = 3) -> list[tuple[Chunk, float]]:
        q = tokenize(query)
        scored = []
        for i, tf in enumerate(self.tf):
            dl = len(self.docs[i])
            s = 0.0
            for t in q:
                if t in tf:
                    f = tf[t]
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            if s > 0:
                scored.append((self.chunks[i], s))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:k]

    def search_documents(self, query: str, k: int = 3) -> list[tuple[Chunk, float]]:
        """Search at section level, then return whole runbooks ranked by their best section.

        A symptom section usually matches the logs best, but the fix lives in the
        remediation section of the same runbook, so the model needs the full document.
        """
        best: dict[str, float] = {}
        for chunk, score in self.search(query, k=len(self.chunks)):
            best.setdefault(chunk.source, score)
        docs = []
        for source, score in sorted(best.items(), key=lambda x: x[1], reverse=True)[:k]:
            sections = [c for c in self.chunks if c.source == source]
            body = "\n\n".join(f"## {c.title}\n{c.text}" for c in sections)
            docs.append((Chunk(source, sections[0].title.split(" > ")[0], body), score))
        return docs
