"""Creates the Google Gen AI client with explicit credentials, so it can never pick up another account."""

import asyncio
import json
import os
import subprocess
from datetime import UTC, datetime

import google.auth
from google import genai
from google.auth import credentials
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request

from app.config import Settings

SCOPE = "https://www.googleapis.com/auth/cloud-platform"
# Ask gcloud for a new token unless the saved one is good for at least this long.
MINIMUM_LIFETIME = "30m"


class GcloudCredentials(credentials.Credentials):
    """Short-lived tokens from one named gcloud configuration, ignoring the machine's default login."""

    def __init__(self, configuration: str) -> None:
        super().__init__()
        self._configuration = configuration

    def refresh(self, request: object) -> None:
        env = {k: v for k, v in os.environ.items() if not k.startswith("CLOUDSDK_") or k == "CLOUDSDK_CONFIG"}
        env["CLOUDSDK_ACTIVE_CONFIG_NAME"] = self._configuration
        command = ["gcloud", "config", "config-helper", f"--min-expiry={MINIMUM_LIFETIME}", "--format=json"]
        try:
            result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=30, check=True)
            credential = json.loads(result.stdout)["credential"]
            token, expiry = credential["access_token"], datetime.fromisoformat(credential["token_expiry"])
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            # The cause is left out on purpose: it can contain the token.
            message = f"gcloud could not sign in with configuration {self._configuration!r}"
            raise RefreshError(message) from None
        self.token = token
        self.expiry = expiry.astimezone(UTC).replace(tzinfo=None)  # google-auth expects UTC without a zone


def create_client(settings: Settings) -> genai.Client:
    if not settings.gcp_project:
        raise ValueError("Set GCP_PROJECT and GCP_ALLOWED_PROJECTS in .env. See .env.example.")
    if settings.gcp_auth == "gcloud":
        creds = GcloudCredentials(settings.gcloud_configuration)
    else:
        creds, _ = google.auth.default(scopes=[SCOPE])
    return genai.Client(vertexai=True, project=settings.gcp_project, location=settings.gcp_location, credentials=creds)


async def warm_up(client: genai.Client) -> None:
    """Fetch the first token off the event loop, so the first question is not slowed down."""
    creds = client._api_client._credentials
    if creds is not None and not creds.valid:
        await asyncio.to_thread(creds.refresh, Request())


def discard_token(client: genai.Client) -> None:
    """Forget a token Google rejected, so the next call signs in again."""
    creds = client._api_client._credentials
    if creds is not None:
        creds.token = None
