"""Turns text into vectors with the Gemini embedding model."""

import asyncio
from typing import Protocol

import numpy as np
from google import genai
from google.genai import errors, types

from app.google_client import discard_token

PARALLEL_CALLS = 8


class Embedder(Protocol):
    name: str

    async def embed_documents(self, texts: list[str]) -> np.ndarray: ...
    async def embed_query(self, text: str) -> np.ndarray: ...


def normalize(vectors: np.ndarray) -> np.ndarray:
    lengths = np.linalg.norm(vectors, axis=-1, keepdims=True)
    return vectors / np.where(lengths == 0, 1, lengths)


class GeminiEmbedder:
    def __init__(self, client: genai.Client, model: str, dimensions: int) -> None:
        self._client = client
        self._model = model
        self._dimensions = dimensions
        self.name = f"{model}@{dimensions}"

    async def _embed(self, text: str) -> np.ndarray:
        # One text per call: this model can merge several texts into a single vector.
        config = types.EmbedContentConfig(output_dimensionality=self._dimensions)
        embed = self._client.aio.models.embed_content
        try:
            response = await embed(model=self._model, contents=text, config=config)
        except errors.APIError as error:
            if error.code != 401:
                raise
            discard_token(self._client)
            response = await embed(model=self._model, contents=text, config=config)
        values = response.embeddings[0].values if response.embeddings else None
        if not values or len(values) != self._dimensions:
            raise RuntimeError("The embedding model returned an unexpected vector")
        return np.asarray(values, dtype=np.float32)

    async def embed_documents(self, texts: list[str]) -> np.ndarray:
        limit = asyncio.Semaphore(PARALLEL_CALLS)

        async def one(text: str) -> np.ndarray:
            async with limit:
                return await self._embed(text)

        return normalize(np.stack(await asyncio.gather(*map(one, texts))))

    async def embed_query(self, text: str) -> np.ndarray:
        # This model takes its task as an instruction in the text, not as a setting.
        return normalize(await self._embed(f"task: search result | query: {text}"))
