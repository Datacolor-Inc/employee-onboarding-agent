"""Stores chunks and vectors in SQLite and searches them by meaning and by keyword."""

import hashlib
import logging
import math
import re
import sqlite3
from collections import Counter
from pathlib import Path

import numpy as np
from pydantic import BaseModel

from app.knowledge.chunker import Chunk
from app.knowledge.embedder import Embedder

logger = logging.getLogger(__name__)

WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
STOP_WORDS = frozenset(
    """a an and are as at be before by can do does for from get have how i if in is it me my need of on or
    should that the this to what when where which who will with you your""".split()  # noqa: SIM905
)
KEYWORD_WEIGHT = 0.15
VIDEO_LIMIT = 2  # video parts come on top of the guides, so they never push an approved guide out


class SearchHit(BaseModel):
    chunk: Chunk
    score: float


class SearchResult(BaseModel):
    hits: list[SearchHit]
    mode: str  # "semantic" or "keyword"


def fingerprint(chunks: list[Chunk], embedder_name: str) -> str:
    content = embedder_name + "".join(chunk.model_dump_json() for chunk in chunks)
    return hashlib.sha256(content.encode()).hexdigest()


def _words(text: str) -> list[str]:
    found = []
    for word in WORD.findall(text.lower()):
        if word not in STOP_WORDS:
            found.append(word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word)
    return found


def save_index(path: Path, chunks: list[Chunk], vectors: np.ndarray, embedder_name: str) -> None:
    if len(chunks) != len(vectors):
        raise ValueError("Every chunk needs exactly one vector")
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        with connection:
            connection.execute("DROP TABLE IF EXISTS chunks")
            connection.execute("DROP TABLE IF EXISTS about")
            connection.execute("CREATE TABLE chunks (id TEXT PRIMARY KEY, body TEXT, vector BLOB)")
            connection.execute("CREATE TABLE about (fingerprint TEXT)")
            rows = [
                (c.id, c.model_dump_json(), v.astype("<f4").tobytes()) for c, v in zip(chunks, vectors, strict=True)
            ]
            connection.executemany("INSERT INTO chunks VALUES (?, ?, ?)", rows)
            connection.execute("INSERT INTO about VALUES (?)", (fingerprint(chunks, embedder_name),))
    finally:
        connection.close()


def load_vectors(path: Path, chunks: list[Chunk], embedder_name: str) -> np.ndarray | None:
    """Return stored vectors only if they match the current documents and model."""
    if not path.exists():
        return None
    connection = sqlite3.connect(path)
    try:
        saved = connection.execute("SELECT fingerprint FROM about").fetchone()
        if saved is None or saved[0] != fingerprint(chunks, embedder_name):
            return None
        stored = dict(connection.execute("SELECT id, vector FROM chunks"))
        return np.stack([np.frombuffer(stored[chunk.id], dtype="<f4") for chunk in chunks])
    except (sqlite3.DatabaseError, KeyError, ValueError):
        return None
    finally:
        connection.close()


class KnowledgeIndex:
    """Searches the guides one person is allowed to see."""

    def __init__(self, chunks: list[Chunk], vectors: np.ndarray | None, embedder: Embedder | None) -> None:
        self._chunks = chunks
        self._vectors = vectors
        self._embedder = embedder
        # Titles count twice: they say what a section is about.
        self._terms = [Counter(_words(f"{c.title} {c.heading} {c.heading} {c.text}")) for c in chunks]
        self._average = sum(t.total() for t in self._terms) / max(len(chunks), 1)
        self._documents = Counter(word for terms in self._terms for word in terms)

    @property
    def ready(self) -> bool:
        return self._vectors is not None and self._embedder is not None

    def get(self, title: str, section: str) -> Chunk | None:
        return next((c for c in self._chunks if (c.title, c.section) == (title, section)), None)

    def _keyword_scores(self, query: str) -> np.ndarray:
        """BM25: rare words count more, and long sections get no advantage."""
        scores = np.zeros(len(self._chunks), dtype=np.float32)
        for word in set(_words(query)):
            matching = self._documents.get(word, 0)
            if not matching:
                continue
            rarity = math.log(1 + (len(self._chunks) - matching + 0.5) / (matching + 0.5))
            for i, terms in enumerate(self._terms):
                if count := terms[word]:
                    length = 0.25 + 0.75 * terms.total() / self._average
                    scores[i] += rarity * count * 2.2 / (count + 1.2 * length)
        return scores

    async def search(self, query: str, *, role: str | None, state: str | None, limit: int = 5) -> SearchResult:
        query = query.strip()
        allowed = [i for i, c in enumerate(self._chunks) if c.role in ("all", role) and c.state in ("all", state)]
        if not query or not allowed:
            return SearchResult(hits=[], mode="keyword")

        keyword = self._keyword_scores(query)
        top = max((keyword[i] for i in allowed), default=0)
        scaled = keyword / top if top > 0 else keyword
        scores, mode = scaled, "keyword"
        if self._vectors is not None and self._embedder is not None:
            try:
                vector = await self._embedder.embed_query(query)
                scores, mode = self._vectors @ vector + KEYWORD_WEIGHT * scaled, "semantic"
            except Exception:
                logger.warning("Query embedding failed; using keyword search", exc_info=True)

        ranked = [i for i in sorted(allowed, key=lambda i: float(scores[i]), reverse=True) if scores[i] > 0]
        guides = [i for i in ranked if self._chunks[i].video_url is None][:limit]
        videos = [i for i in ranked if self._chunks[i].video_url][:VIDEO_LIMIT]
        hits = [SearchHit(chunk=self._chunks[i], score=round(float(scores[i]), 4)) for i in guides + videos]
        return SearchResult(hits=hits, mode=mode)
