"""Checks search quality with real embeddings: is the right section in the top three?"""

import asyncio

from app.config import get_settings
from app.google_client import create_client
from app.knowledge.embedder import GeminiEmbedder
from app.knowledge.index import KnowledgeIndex, load_vectors
from app.knowledge.videos import load_knowledge

FIN, ENG = ("finance", "CA"), ("engineering", "WA")
QUESTIONS = [
    ("What can I do for close today?", FIN, "Finance close guide § 2.1"),
    ("Can I approve my own journal?", FIN, "Finance access profile § 3.2"),
    ("Who checks my journal entries?", FIN, "Finance close guide § 2.4"),
    ("Why is my journal preparation access on hold?", FIN, "Finance access profile § 2.2"),
    ("What does SOD-07 mean?", FIN, "Finance access profile § 3.3"),
    ("How long does the month end take?", FIN, "Finance close guide § 1.2"),
    ("A number in the report looks wrong, what now?", FIN, "Finance close guide § 2.2"),
    ("The portal says I passed but I have no completion ID", FIN, "Training policy § 1.2"),
    ("When is harassment training due in California?", FIN, "California supplement § 1.2"),
    ("I lost my security key", FIN, "IT and security guide § 1.2"),
    ("Which ID documents should I bring for my I-9?", FIN, "First-day guide § 1.3"),
    ("I need help with a health condition", FIN, "First-day guide § 3.2"),
    ("The ticket is closed but I can't open the tool", FIN, "Access verification guide § 1.4"),
    ("Can I release my own code change?", ENG, "Engineering setup guide § 2.2"),
    ("What training do I need for repository access?", ENG, "Training policy § 2.3"),
    ("What three questions should I ask before using personal data?", FIN, "Data privacy video § 2"),
    ("How do I spot a phishing message?", FIN, "Security awareness video § 3"),
    ("What are the three kinds of control?", FIN, "Financial controls essentials video § 2"),
    ("Can harassment come from a customer?", FIN, "California harassment prevention video § 2"),
    ("What are the four secure coding habits?", ENG, "Secure coding video § 2"),
    ("What steps does a change go through?", ENG, "Change management video § 2"),
]
UNANSWERABLE = ["What is my relocation allowance?", "Can I bring my dog to the office?", "What is the share price?"]


async def main() -> None:
    settings = get_settings()
    chunks = load_knowledge(settings)
    embedder = GeminiEmbedder(create_client(settings), settings.embedding_model, settings.embedding_dimensions)
    vectors = load_vectors(settings.data_dir / "knowledge.sqlite", chunks, embedder.name)
    if vectors is None:
        raise SystemExit("Build the index first: uv run python -m scripts.build_index")
    index = KnowledgeIndex(chunks, vectors, embedder)

    async def run(question: str, person: tuple[str, str]):
        return await index.search(question, role=person[0], state=person[1])

    results = await asyncio.gather(*(run(q, person) for q, person, _ in QUESTIONS))
    first = top_three = in_reach = 0
    for (question, _, wanted), result in zip(QUESTIONS, results, strict=True):
        # Guides and videos have their own places in the results, so each is ranked among its own kind.
        video = " video § " in wanted
        found = [hit.chunk.citation for hit in result.hits if bool(hit.chunk.video_url) == video]
        rank = found.index(wanted) + 1 if wanted in found else None
        first += rank == 1
        in_reach += rank is not None
        top_three += rank is not None and rank <= 3
        print(
            f"{rank or 'MISS':>4}  {result.hits[0].score:.3f}  {question}" + ("" if rank == 1 else f"  -> {found[0]}")
        )
    total = len(QUESTIONS)
    print(f"\nTop result: {first}/{total}   Top three: {top_three}/{total}   Top five: {in_reach}/{total}")
    print("\nNo guide covers these:")
    for question, result in zip(UNANSWERABLE, await asyncio.gather(*(run(q, FIN) for q in UNANSWERABLE)), strict=True):
        print(f"      {result.hits[0].score:.3f}  {question}  -> {result.hits[0].chunk.citation}")
    # The agent reads five sections, so every answer must be in reach. All but one in the top three is the baseline.
    if in_reach < len(QUESTIONS) or top_three < len(QUESTIONS) - 1:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
