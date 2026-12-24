"""The Google sign-in must use one named gcloud configuration and nothing else."""

import json
import subprocess
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest
from google.auth.exceptions import RefreshError
from google.genai import errors, types

from app import google_client
from app.agent.llm import GeminiModel, ModelError
from app.google_client import GcloudCredentials, create_client, warm_up
from app.knowledge.embedder import GeminiEmbedder


@pytest.fixture
def gcloud(monkeypatch):
    expiry = (datetime.now(UTC) + timedelta(minutes=40)).strftime("%Y-%m-%dT%H:%M:%SZ")
    seen = {"credential": {"access_token": "token-1", "token_expiry": expiry}}

    def run(command, env, **_):
        seen.update(command=command, env=env)
        return SimpleNamespace(stdout=json.dumps({"credential": seen["credential"]}))

    monkeypatch.setattr(google_client.subprocess, "run", run)
    return seen


async def test_uses_only_the_named_configuration(settings, gcloud, monkeypatch):
    monkeypatch.setenv("CLOUDSDK_CORE_PROJECT", "another-client")
    monkeypatch.setenv("CLOUDSDK_AUTH_IMPERSONATE_SERVICE_ACCOUNT", "someone@else")
    client = create_client(settings)
    await warm_up(client)
    creds = client._api_client._credentials
    assert creds.token == "token-1" and creds.valid
    sdk = {k: v for k, v in gcloud["env"].items() if k.startswith("CLOUDSDK_")}
    assert sdk == {"CLOUDSDK_ACTIVE_CONFIG_NAME": "onboarding-agent"}
    assert client._api_client.project == "example-project"


@pytest.mark.parametrize("problem", [FileNotFoundError(), subprocess.TimeoutExpired("gcloud", 1)])
def test_sign_in_problem_is_clear(monkeypatch, problem):
    def fail(*_, **__):
        raise problem

    monkeypatch.setattr(google_client.subprocess, "run", fail)
    with pytest.raises(RefreshError, match="onboarding-agent"):
        GcloudCredentials("onboarding-agent").refresh(None)


class FakeModels:
    def __init__(self, size):
        self.size, self.texts = size, []
        self.aio = self.models = self

    async def embed_content(self, model, contents, config):
        self.texts.append(contents)
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[3.0] * self.size)])


async def test_embedder():
    fake = FakeModels(4)
    embedder = GeminiEmbedder(fake, "m", 4)
    documents = await embedder.embed_documents(["a", "b"])
    assert documents.shape == (2, 4) and np.allclose(np.linalg.norm(documents, axis=1), 1)
    await embedder.embed_query("q")
    assert fake.texts == ["a", "b", "task: search result | query: q"]
    with pytest.raises(RuntimeError):
        await GeminiEmbedder(FakeModels(3), "m", 4).embed_query("q")


async def test_uses_the_real_expiry_time(settings, gcloud):
    """gcloud can return a token that is nearly used up. Assuming a full lifetime caused 401 errors."""
    client = create_client(settings)
    await warm_up(client)
    creds = client._api_client._credentials
    left = creds.expiry - datetime.now(UTC).replace(tzinfo=None)
    assert timedelta(minutes=38) < left <= timedelta(minutes=40)
    assert any(part.startswith("--min-expiry=") for part in gcloud["command"])
    gcloud["credential"]["token_expiry"] = "2020-01-01T00:00:00Z"
    creds.refresh(None)
    assert creds.expired


@pytest.mark.parametrize(
    "output", ["", "not json", "{}", '{"credential": null}', '{"credential": {"access_token": "s"}}']
)
def test_unreadable_gcloud_answer_is_a_clear_error(monkeypatch, output):
    monkeypatch.setattr(google_client.subprocess, "run", lambda *_, **__: SimpleNamespace(stdout=output))
    with pytest.raises(RefreshError) as caught:
        GcloudCredentials("onboarding-agent").refresh(None)
    assert caught.value.__cause__ is None


class ExpiringClient:
    """Rejects the first token, then accepts a new one if `recovers`."""

    def __init__(self, recovers=True):
        self.creds = SimpleNamespace(token="old")
        self._api_client = SimpleNamespace(_credentials=self.creds)
        self.aio = self.models = self
        self.recovers, self.calls = recovers, 0

    def _check(self):
        self.calls += 1
        if self.creds.token == "old" or not self.recovers:
            raise errors.APIError(401, {"error": {"message": "expired"}})

    async def generate_content_stream(self, **_):
        self._check()

        async def chunks():
            content = types.Content(role="model", parts=[types.Part(text="ok")])
            yield types.GenerateContentResponse(candidates=[types.Candidate(content=content)])

        return chunks()

    async def embed_content(self, **_):
        self._check()
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[1.0, 0.0])])


@pytest.fixture
def no_wait(monkeypatch):
    async def skip(_):
        return None

    monkeypatch.setattr("app.agent.llm.asyncio.sleep", skip)


async def test_rejected_token_is_replaced(no_wait):
    client = ExpiringClient()
    items = [i async for i in GeminiModel(client, "m").stream("s", [], [])]
    assert items[-1].text == "ok" and client.calls == 2 and client.creds.token is None
    client = ExpiringClient()
    await GeminiEmbedder(client, "m", 2).embed_query("q")
    assert client.calls == 2


async def test_second_rejection_gives_up(no_wait):
    client = ExpiringClient(recovers=False)
    with pytest.raises(ModelError):
        [i async for i in GeminiModel(client, "m").stream("s", [], [])]
    assert client.calls == 2


def test_missing_project_is_a_clear_error(settings):
    with pytest.raises(ValueError, match="GCP_PROJECT"):
        create_client(settings.model_copy(update={"gcp_project": ""}))
