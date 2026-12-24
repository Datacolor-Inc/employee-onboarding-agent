"""Application entry point: uv run uvicorn app.main:app --port 8000"""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.agent.llm import GeminiModel, LanguageModel
from app.agent.runner import Agent
from app.api import router
from app.config import Settings, get_settings
from app.container import Container, build_container
from app.google_client import create_client, warm_up
from app.knowledge.embedder import Embedder, GeminiEmbedder
from app.knowledge.index import KnowledgeIndex, load_vectors
from app.knowledge.videos import load_knowledge

logger = logging.getLogger(__name__)


async def _google_parts(settings: Settings) -> tuple[LanguageModel, Embedder]:
    client = create_client(settings)
    try:
        await warm_up(client)
    except Exception:
        logger.warning("Google sign-in failed at startup; it will be retried on the first question", exc_info=True)
    embedder = GeminiEmbedder(client, settings.embedding_model, settings.embedding_dimensions)
    return GeminiModel(client, settings.gemini_model), embedder


def create_app(
    settings: Settings | None = None,
    container: Container | None = None,
    model: LanguageModel | None = None,
    embedder: Embedder | None = None,
    connect_google: Callable = _google_parts,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        parts = container or build_container(settings)
        language_model, text_embedder = model, embedder
        if language_model is None:
            language_model, text_embedder = await connect_google(settings)
        chunks = load_knowledge(settings)
        vectors = None
        if text_embedder is not None:
            vectors = load_vectors(settings.data_dir / "knowledge.sqlite", chunks, text_embedder.name)
        if vectors is None:
            logger.warning("No current search index. Using keyword search until scripts.build_index is run.")
        app.state.container = parts
        app.state.agent = Agent(language_model, parts.service, KnowledgeIndex(chunks, vectors, text_embedder))
        yield
        await parts.close()

    app = FastAPI(title="Employee onboarding", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts.split(","))
    app.include_router(router)
    if settings.static_dir.exists():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="ui")
    return app


app = create_app()
