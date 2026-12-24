"""Turns each part of a course video into a searchable section, with the moment it starts."""

import json
from pathlib import Path

from app.config import Settings
from app.knowledge.chunker import Chunk, load_chunks

OWNER = "Learning Operations"


def load_course_chunks(courses_file: Path, times_file: Path) -> list[Chunk]:
    """One section per slide: what is said, then what is on screen."""
    courses = json.loads(courses_file.read_text(encoding="utf-8"))
    times = json.loads(times_file.read_text(encoding="utf-8"))
    chunks = []
    for course in courses:
        starts = times.get(course["slug"], [])
        if len(starts) != len(course["slides"]):
            raise ValueError(f"{course['title']} has no times for every slide. Run scripts.build_course_videos.")
        for number, (slide, start) in enumerate(zip(course["slides"], starts, strict=True), 1):
            spoken = " ".join(line["say"] for line in slide["lines"])
            shown = "; ".join(line["show"] for line in slide["lines"] if line.get("show"))
            chunks.append(
                Chunk(
                    id=f"video-{course['slug']}:{number}",
                    title=f"{course['title']} video",
                    section=f"§ {number}",
                    heading=slide["title"],
                    text=f"{spoken}\n\nOn screen: {shown}",
                    owner=OWNER,
                    role=course["role"],
                    state=course["state"],
                    version="1.0",
                    effective="2027-01-01",
                    video_url=f"/#courses/{course['slug']}?t={int(start)}",
                    starts_at=int(start),
                )
            )
    return chunks


def load_knowledge(settings: Settings) -> list[Chunk]:
    """Everything the agent can search: the guides, then the course videos."""
    return load_chunks(settings.docs_dir) + load_course_chunks(settings.courses_file, settings.course_times_file)
