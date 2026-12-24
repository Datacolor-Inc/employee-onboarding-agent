import numpy as np
import pytest

from app.config import Settings
from app.knowledge.chunker import MAX_WORDS, chunk_document, load_chunks
from app.knowledge.index import KnowledgeIndex, load_vectors, save_index

DOCS = Settings(_env_file=None).docs_dir
HEADER = """---
doc_id: guide
title: Guide
owner: Team
role: all
state: all
version: 1.0
effective: 2027-01-01
---
"""


class FakeEmbedder:
    name = "fake@2"

    def __init__(self, fail=False):
        self.fail = fail

    async def embed_documents(self, texts):
        return np.eye(2, dtype=np.float32)[: len(texts)]

    async def embed_query(self, text):
        if self.fail:
            raise RuntimeError("no embedding service")
        return np.array([0, 1], dtype=np.float32)


@pytest.fixture(scope="module")
def chunks():
    return load_chunks(DOCS)


def test_real_documents_become_one_chunk_per_section(chunks):
    assert len(chunks) == 56 == len({c.id for c in chunks}) == len({c.citation for c in chunks})
    assert not any("<!--" in c.text or "\n## " in c.text for c in chunks)


def test_labels_and_overrides(chunks):
    by_citation = {c.citation: c for c in chunks}
    assert by_citation["Finance access profile § 3.2"].role == "finance"
    assert by_citation["Training policy § 1.2"].role == "all"
    assert by_citation["Training policy § 2.3"].role == "engineering"
    assert by_citation["California supplement § 1.2"].state == "CA"


def test_long_sections_split_between_paragraphs_only():
    paragraph = " ".join(["word"] * 150) + "."
    chunks = chunk_document(HEADER + "### § 1.1 Long\n" + "\n\n".join([paragraph] * 4))
    assert len(chunks) == 2 and {c.section for c in chunks} == {"§ 1.1"}
    assert all(len(c.text.split()) <= MAX_WORDS and c.text.endswith(".") for c in chunks)
    assert len({c.id for c in chunks}) == 2


@pytest.mark.parametrize(
    "source",
    [
        "no header",
        HEADER,
        HEADER + "### § 1.1 Empty\n",
        HEADER.replace("owner: Team\n", "") + "### § 1.1 A\ntext",
        HEADER + "### § 1.1 A\ntext\n### § 1.1 B\ntext",
    ],
    ids=["no-labels", "no-sections", "empty-section", "missing-label", "repeated-section"],
)
def test_bad_documents_are_refused(source):
    with pytest.raises(ValueError):
        chunk_document(source)


def test_empty_folder_is_refused(tmp_path):
    with pytest.raises(ValueError):
        load_chunks(tmp_path)


@pytest.mark.parametrize(("role", "state"), [("finance", "CA"), ("engineering", "WA"), (None, None)])
async def test_people_only_see_their_own_guides(chunks, role, state):
    index = KnowledgeIndex(chunks, None, None)
    for query in ("journal ledger close", "code repository deploy", "California training", "access training"):
        result = await index.search(query, role=role, state=state, limit=60)
        assert all(h.chunk.role in ("all", role) and h.chunk.state in ("all", state) for h in result.hits)


async def test_keyword_search_finds_exact_codes(chunks):
    result = await KnowledgeIndex(chunks, None, None).search("SOD-07", role="finance", state="CA")
    assert result.mode == "keyword" and "SOD-07" in result.hits[0].chunk.text + result.hits[0].chunk.heading


@pytest.mark.parametrize("query", ["", "   ", "the of and", "zzzz qqqq", "???"])
async def test_nothing_to_find(chunks, query):
    assert (await KnowledgeIndex(chunks, None, None).search(query, role="finance", state="CA")).hits == []


async def test_meaning_search_and_fallback(chunks):
    pair, vectors = chunks[:2], np.eye(2, dtype=np.float32)
    good = await KnowledgeIndex(pair, vectors, FakeEmbedder()).search("zzzz", role=None, state=None)
    assert good.mode == "semantic" and good.hits[0].chunk == pair[1]
    word = pair[0].heading.split()[0]
    fallback = await KnowledgeIndex(pair, vectors, FakeEmbedder(fail=True)).search(
        f"{word} {pair[0].heading}", role=None, state=None
    )
    assert fallback.mode == "keyword"


def test_stored_vectors_are_used_only_while_current(tmp_path, chunks):
    path, pair, vectors = tmp_path / "k.sqlite", chunks[:2], np.eye(2, dtype=np.float32)
    assert load_vectors(path, pair, "m") is None
    save_index(path, pair, vectors, "m")
    assert np.array_equal(load_vectors(path, pair, "m"), vectors)
    assert load_vectors(path, pair, "other-model") is None
    edited = [pair[0].model_copy(update={"text": "changed"}), pair[1]]
    assert load_vectors(path, edited, "m") is None
    path.write_bytes(b"not a database at all, just text " * 40)
    assert load_vectors(path, pair, "m") is None
    with pytest.raises(ValueError):
        save_index(tmp_path / "x.sqlite", pair, vectors[:1], "m")
