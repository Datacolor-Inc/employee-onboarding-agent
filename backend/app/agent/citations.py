"""Checks that every cited section was really retrieved."""

import re
from typing import Any

from app.knowledge.chunker import Chunk

BRACKETS = re.compile(r"\[([^\[\]]*§[^\[\]]*)\]")
# A title may be left out after the first one: [Finance close guide § 2.1, § 2.3]
CITATION = re.compile(r"(?:\band\s+(?=§))?([^§;,]*)§\s*(\d+(?:\.\d+)*)?")


def check_citations(answer: str, retrieved: dict[str, Chunk]) -> list[dict[str, Any]]:
    known = {citation.lower(): chunk for citation, chunk in retrieved.items()}
    found: dict[str, dict[str, Any]] = {}
    for bracket in BRACKETS.findall(answer):
        last_title = ""
        for title, number in CITATION.findall(bracket):
            last_title = title.strip() or last_title
            citation = f"{last_title} § {number}".strip()
            chunk = known.get(citation.lower())
            details = chunk.model_dump(exclude={"id", "role", "state"}) if chunk else {}
            name = chunk.citation if chunk else citation
            found.setdefault(name.lower(), {"citation": name, "verified": chunk is not None, **details})
    return list(found.values())
