"""Every assigned course must have a working video, captions and page address."""

import json

import pytest

from app.agent.citations import check_citations
from app.config import PROJECT_ROOT, Settings
from app.knowledge.index import VIDEO_LIMIT, KnowledgeIndex
from app.knowledge.videos import load_course_chunks, load_knowledge
from app.mocks.seed import COURSES, video_url

FRONTEND = PROJECT_ROOT / "frontend"
CATALOG = {c["title"]: c for c in json.loads((FRONTEND / "src" / "courses.json").read_text())}
TITLES = sorted({title for courses in COURSES.values() for title, _ in courses})


@pytest.mark.parametrize("title", TITLES)
def test_assigned_course_has_a_page_video_captions_and_poster(title):
    assert video_url(title) == f"/#courses/{CATALOG[title]['slug']}"
    for kind in ("mp4", "vtt", "jpg"):
        file = FRONTEND / "public" / "courses" / f"{CATALOG[title]['slug']}.{kind}"
        assert file.stat().st_size > 500


@pytest.mark.parametrize("title", TITLES)
def test_captions_hold_the_whole_narration(title):
    captions = (FRONTEND / "public" / "courses" / f"{CATALOG[title]['slug']}.vtt").read_text()
    spoken = " ".join(line for line in captions.splitlines()[1:] if line and "-->" not in line)
    assert spoken == " ".join(line["say"] for slide in CATALOG[title]["slides"] for line in slide["lines"])


async def test_training_records_carry_the_video_address(container):
    courses = await container.service.training.get_courses("H-10482")
    assert {c.course: c.video_url for c in courses}["Data privacy"] == "/#courses/data-privacy"


@pytest.fixture(scope="module")
def knowledge():
    return load_knowledge(Settings(_env_file=None))


def test_every_slide_is_searchable_with_its_moment(knowledge):
    videos = [c for c in knowledge if c.video_url]
    assert len(videos) == sum(len(c["slides"]) for c in CATALOG.values()) == 32
    assert len({c.id for c in knowledge}) == len({c.citation for c in knowledge}) == len(knowledge)
    part = next(c for c in videos if c.citation == "Data privacy video § 2")
    assert part.video_url == f"/#courses/data-privacy?t={part.starts_at}"
    assert "Do I need it for this task?" in part.text


@pytest.mark.parametrize("title", TITLES)
def test_slide_times_match_the_captions(title):
    slug = CATALOG[title]["slug"]
    times = json.loads((FRONTEND / "src" / "course-times.json").read_text())[slug]
    lines = (FRONTEND / "public" / "courses" / f"{slug}.vtt").read_text().splitlines()
    for start, slide in zip(times, CATALOG[title]["slides"], strict=True):
        caption = next(i for i, line in enumerate(lines) if line and slide["lines"][0]["say"].startswith(line))
        minutes, seconds = lines[caption - 1].split(" --> ")[0].split(":")
        assert abs(int(minutes) * 60 + float(seconds) - start) < 0.1


def test_missing_slide_times_are_refused(tmp_path):
    (tmp_path / "times.json").write_text("{}")
    with pytest.raises(ValueError, match="no times"):
        load_course_chunks(FRONTEND / "src" / "courses.json", tmp_path / "times.json")


@pytest.mark.parametrize(
    ("role", "state", "hidden"),
    [("finance", "CA", "Secure coding"), ("engineering", "WA", "Segregation"), ("engineering", "WA", "California")],
)
async def test_people_only_find_videos_for_their_role_and_state(knowledge, role, state, hidden):
    index = KnowledgeIndex(knowledge, None, None)
    for query in ("code review change", "journal approve vendor", "harassment California"):
        hits = (await index.search(query, role=role, state=state)).hits
        assert not any(h.chunk.title.startswith(hidden) for h in hits if h.chunk.video_url)


async def test_videos_never_push_out_a_guide(knowledge):
    guides = [c for c in knowledge if not c.video_url]
    for query in ("security key password", "approve a journal", "completion ID course"):
        alone = await KnowledgeIndex(guides, None, None).search(query, role="finance", state="CA")
        both = await KnowledgeIndex(knowledge, None, None).search(query, role="finance", state="CA")
        assert len([h for h in both.hits if not h.chunk.video_url]) == len(alone.hits)
        assert len([h for h in both.hits if h.chunk.video_url]) <= VIDEO_LIMIT


def test_a_video_citation_carries_its_link(knowledge):
    part = next(c for c in knowledge if c.citation == "Data privacy video § 2")
    [source] = check_citations("Ask first [Data privacy video § 2].", {part.citation: part})
    assert source["verified"] and source["video_url"] == part.video_url
