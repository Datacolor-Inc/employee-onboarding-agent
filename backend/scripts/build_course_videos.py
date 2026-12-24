"""Makes the short course videos, with narration and captions, from frontend/src/courses.json.

Run with: uv run python -m scripts.build_course_videos [slug ...]
Needs ffmpeg and a Chromium browser. The narration uses a Gemini voice and costs a little.
"""

import asyncio
import hashlib
import html
import json
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

from google.genai import types

from app.config import PROJECT_ROOT, get_settings
from app.google_client import create_client, warm_up

FRONTEND = PROJECT_ROOT / "frontend"
OUTPUT = FRONTEND / "public" / "courses"
TIMES = FRONTEND / "src" / "course-times.json"
VOICE_MODEL, VOICE = "gemini-2.5-flash-tts", "Kore"
RATE = 24000
SECONDS_BETWEEN_CALLS = 7  # the voice model allows few requests a minute
PAUSE = 0.7  # seconds of silence after each slide
FONT = FRONTEND / "node_modules/@fontsource-variable/ibm-plex-sans/files/ibm-plex-sans-latin-wght-normal.woff2"

PAGE = """<!doctype html><meta charset="utf-8"><style>
@font-face {{ font-family: Plex; src: url("{font}"); font-weight: 100 700 }}
* {{ margin: 0; box-sizing: border-box }}
body {{ width: 1920px; height: 1080px; background: #fff; font-family: Plex; color: #17212e; padding: 70px 140px }}
img {{ height: 52px }}
/* The lower fifth stays empty for captions. */
.course {{ margin-top: 60px; font-size: 34px; color: #586474 }}
h1 {{ margin-top: 14px; font-size: 84px; font-weight: 600; color: #011f47; letter-spacing: -1px }}
ul {{ margin-top: 48px; padding: 0; list-style: none }}
li {{ font-size: 44px; line-height: 1.25; margin-bottom: 22px; padding: 14px 0 14px 36px;
  border-left: 6px solid #011f47 }}
.hidden {{ visibility: hidden }}
.bar {{ position: absolute; left: 0; bottom: 0; height: 12px; background: #011f47; width: {progress}% }}
</style><img src="{logo}"><p class="course">{course}</p><h1>{title}</h1><ul>{points}</ul><div class="bar"></div>"""


def browser() -> str:
    cache = Path.home() / "Library/Caches/ms-playwright"
    found = [p for p in cache.glob("chromium_headless_shell-*/*/*headless*shell*") if p.is_file()]
    return str(found[0]) if found else "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def draw(course: dict, slide_number: int, shown: int, target: Path) -> None:
    slide = course["slides"][slide_number]
    points = [line["show"] for line in slide["lines"] if line.get("show")]
    items = "".join(
        f'<li class="{"" if i < shown else "hidden"}">{html.escape(point)}</li>' for i, point in enumerate(points)
    )
    page = target.with_suffix(".html")
    page.write_text(
        PAGE.format(
            font=FONT.as_uri(),
            logo=(FRONTEND / "public/logo.png").as_uri(),
            course=html.escape(course["title"]),
            title=html.escape(slide["title"]),
            points=items,
            progress=round(100 * (slide_number + 1) / len(course["slides"])),
        )
    )
    command = [browser(), "--headless", "--disable-gpu", "--hide-scrollbars", "--allow-file-access-from-files",
               f"--user-data-dir={target.with_suffix('.profile')}", "--window-size=1920,1080",
               f"--screenshot={target}", page.as_uri()]  # fmt: skip
    subprocess.run(command, check=True, capture_output=True, timeout=60)


async def narrate(client, text: str) -> bytes:
    """Return the narration, reusing a saved reading of the same text."""
    saved = get_settings().data_dir / "narration" / f"{hashlib.sha256(f'{VOICE}{text}'.encode()).hexdigest()[:24]}.pcm"
    if not saved.exists():
        audio = await read_aloud(client, text)
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_bytes(audio)
        await asyncio.sleep(SECONDS_BETWEEN_CALLS)
    return saved.read_bytes()


async def read_aloud(client, text: str) -> bytes:
    speech = types.SpeechConfig(
        voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE))
    )
    config = types.GenerateContentConfig(response_modalities=["AUDIO"], speech_config=speech)
    prompt = f"Read this aloud in a warm, clear, professional training voice, at a relaxed pace: {text}"
    for attempt in range(5):
        try:
            reply = await client.aio.models.generate_content(model=VOICE_MODEL, contents=prompt, config=config)
            audio = b"".join(p.inline_data.data for p in reply.candidates[0].content.parts if p.inline_data)
            seconds = len(audio) / 2 / RATE
            # A reading that is far too short or long has skipped or repeated words.
            if 0.035 < seconds / len(text) < 0.12:
                return audio
        except Exception as error:
            if attempt == 4:
                raise
            print("  retrying narration:", type(error).__name__)
        await asyncio.sleep(20)
    raise RuntimeError(f"No usable narration for: {text[:60]}")


def stamp(seconds: float) -> str:
    minutes, rest = divmod(seconds, 60)
    return f"{int(minutes):02}:{rest:06.3f}"


async def build(client, course: dict, limit: asyncio.Semaphore) -> list[float]:
    """Make one video and return the second each slide starts."""

    async def limited(text: str) -> bytes:
        async with limit:
            return await narrate(client, text)

    texts = [" ".join(line["say"] for line in slide["lines"]) for slide in course["slides"]]
    readings = await asyncio.gather(*(limited(text) for text in texts))
    target = OUTPUT / course["slug"]
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        frames: list[tuple[Path, float]] = []
        cues: list[str] = ["WEBVTT\n"]
        sound = bytearray()
        clock = 0.0
        starts: list[float] = []
        for number, (slide, audio) in enumerate(zip(course["slides"], readings, strict=True)):
            spoken = len(audio) / 2 / RATE
            shown = 0
            starts.append(round(clock, 1))
            for position, line in enumerate(slide["lines"]):
                shown += bool(line.get("show"))
                seconds = spoken * len(line["say"]) / sum(len(item["say"]) for item in slide["lines"])
                sentences = re.split(r"(?<=[.?!])\s+", line["say"])
                start = clock
                for sentence in sentences:
                    end = start + seconds * len(sentence) / sum(map(len, sentences))
                    cues.append(f"{stamp(start)} --> {stamp(end)}\n{sentence}\n")
                    start = end
                clock += seconds
                last = position == len(slide["lines"]) - 1
                frame = folder / f"{number}-{position}.png"
                await asyncio.to_thread(draw, course, number, shown, frame)
                frames.append((frame, seconds + (PAUSE if last else 0)))
            sound += audio + bytes(int(PAUSE * RATE) * 2)
            clock += PAUSE
        with wave.open(str(folder / "sound.wav"), "wb") as file:
            file.setnchannels(1)
            file.setsampwidth(2)
            file.setframerate(RATE)
            file.writeframes(bytes(sound))
        listing = "".join(f"file '{path}'\nduration {seconds:.3f}\n" for path, seconds in frames)
        (folder / "frames.txt").write_text(listing + f"file '{frames[-1][0]}'\n")
        command = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(folder / "frames.txt"),
                   "-i", str(folder / "sound.wav"), "-vf", "fps=25,format=yuv420p", "-c:v", "libx264", "-crf", "20",
                   "-tune", "stillimage", "-g", "50", "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "48000", "-c:a", "aac",
                   "-b:a", "128k", "-t", f"{clock:.3f}", "-movflags", "+faststart",
                   str(target.with_suffix(".mp4"))]  # fmt: skip
        await asyncio.to_thread(subprocess.run, command, check=True)
        target.with_suffix(".vtt").write_text("\n".join(cues))
        poster = ["ffmpeg", "-y", "-v", "error", "-i", str(frames[0][0]), "-vf", "scale=1280:-1", "-q:v", "3",
                  "-update", "1", str(target.with_suffix(".jpg"))]  # fmt: skip
        await asyncio.to_thread(subprocess.run, poster, check=True)
    print(f"{course['slug']}: {clock:.0f}s")
    return starts


async def main(only: list[str]) -> None:
    courses = json.loads((FRONTEND / "src/courses.json").read_text())
    if unknown := set(only) - {course["slug"] for course in courses}:
        raise SystemExit(f"No such course: {', '.join(sorted(unknown))}")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    client = create_client(get_settings())
    await warm_up(client)
    limit = asyncio.Semaphore(1)
    chosen = [course for course in courses if not only or course["slug"] in only]
    starts = await asyncio.gather(*(build(client, course, limit) for course in chosen))
    times = json.loads(TIMES.read_text()) if TIMES.exists() else {}
    times |= {course["slug"]: found for course, found in zip(chosen, starts, strict=True)}
    TIMES.write_text(json.dumps(times, indent=2) + "\n")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
