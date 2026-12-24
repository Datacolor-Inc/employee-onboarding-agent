"""Splits the onboarding documents into one chunk per numbered section."""

import re
from pathlib import Path

from pydantic import BaseModel

HEADING = re.compile(r"^### (§ \d+\.\d+) (.+)$", re.MULTILINE)
FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
OVERRIDE = re.compile(r"^<!-- (.+?) -->\n?", re.MULTILINE)
CHAPTER = re.compile(r"^## .+$", re.MULTILINE)
MAX_WORDS = 400


class Chunk(BaseModel):
    id: str
    title: str
    section: str
    heading: str
    text: str
    owner: str
    role: str
    state: str
    version: str
    effective: str
    video_url: str | None = None  # set for a part of a course video
    starts_at: int | None = None  # seconds into that video

    @property
    def citation(self) -> str:
        return f"{self.title} {self.section}"

    @property
    def embedding_text(self) -> str:
        return f"title: {self.title} > {self.heading} | text: {self.text}"


def _labels(block: str, separator: str) -> dict[str, str]:
    pairs = (line.partition(":") for line in block.split(separator) if ":" in line)
    return {key.strip(): value.strip().strip('"') for key, _, value in pairs}


def _split_long(text: str) -> list[str]:
    """Split between paragraphs only, so no sentence, list or table is cut."""
    parts, current = [], []
    for paragraph in text.split("\n\n"):
        if current and sum(len(p.split()) for p in [*current, paragraph]) > MAX_WORDS:
            parts.append("\n\n".join(current))
            current = []
        current.append(paragraph)
    return [*parts, "\n\n".join(current)]


def chunk_document(source: str) -> list[Chunk]:
    header = FRONT_MATTER.match(source)
    if header is None:
        raise ValueError("The document has no label block at the top")
    labels = _labels(header[1], "\n")
    missing = {"doc_id", "title", "owner", "role", "state", "version", "effective"} - labels.keys()
    if missing:
        raise ValueError(f"The document is missing labels: {', '.join(sorted(missing))}")

    pieces = HEADING.split(source[header.end() :])
    chunks: list[Chunk] = []
    seen: set[str] = set()
    for section, heading, raw in zip(pieces[1::3], pieces[2::3], pieces[3::3], strict=True):
        if section in seen:
            raise ValueError(f"{labels['title']} repeats {section}")
        seen.add(section)
        override = OVERRIDE.search(raw)
        section_labels = labels | (_labels(override[1], "|") if override else {})
        text = CHAPTER.sub("", OVERRIDE.sub("", raw)).strip()
        if not text:
            raise ValueError(f"{labels['title']} {section} is empty")
        parts = _split_long(text)
        for number, part in enumerate(parts, 1):
            suffix = f"-{number}" if len(parts) > 1 else ""
            chunks.append(
                Chunk(
                    id=f"{labels['doc_id']}:{section[2:]}{suffix}",
                    section=section,
                    heading=heading.strip(),
                    text=part,
                    **{k: section_labels[k] for k in ("title", "owner", "role", "state", "version", "effective")},
                )
            )
    if not chunks:
        raise ValueError(f"{labels['title']} has no numbered sections")
    return chunks


def load_chunks(directory: Path) -> list[Chunk]:
    files = sorted(directory.glob("*.md"))
    if not files:
        raise ValueError(f"No documents found in {directory}")
    return [chunk for file in files for chunk in chunk_document(file.read_text(encoding="utf-8"))]
