"""Application settings. Secrets come from the environment or the project .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    data_dir: Path = PROJECT_ROOT / "data"
    docs_dir: Path = PROJECT_ROOT / "knowledge" / "docs"
    courses_file: Path = PROJECT_ROOT / "frontend" / "src" / "courses.json"
    course_times_file: Path = PROJECT_ROOT / "frontend" / "src" / "course-times.json"
    static_dir: Path = PROJECT_ROOT / "frontend" / "dist"
    allowed_hosts: str = "localhost,127.0.0.1"

    # Leave empty to serve the mock systems inside this process.
    mock_base_url: str = ""
    http_timeout_seconds: float = 10.0

    tickets_backend: Literal["jira", "mock"] = "jira"
    jira_base_url: str = ""
    jira_email: str = ""
    jira_api_token: SecretStr = SecretStr("")
    jira_project_key: str = "IT"

    gcp_project: str = ""
    # The app refuses any project not listed here, so a stray GCP_PROJECT in the shell cannot redirect it.
    gcp_allowed_projects: str = ""
    gcp_location: str = "global"
    # "gcloud" uses a named gcloud configuration; "adc" uses the Cloud Run identity.
    gcp_auth: Literal["gcloud", "adc"] = "gcloud"
    gcloud_configuration: str = "onboarding-agent"
    gemini_model: str = "gemini-3.8-flash"
    embedding_model: str = "gemini-embedding-2"
    embedding_dimensions: int = 768

    @model_validator(mode="after")
    def project_is_allowed(self) -> Self:
        allowed = {name.strip() for name in self.gcp_allowed_projects.split(",")}
        if self.gcp_project and self.gcp_project not in allowed:
            raise ValueError(f"Google Cloud project {self.gcp_project!r} is not in GCP_ALLOWED_PROJECTS")
        return self

    @property
    def jira_configured(self) -> bool:
        return bool(self.jira_base_url and self.jira_email and self.jira_api_token.get_secret_value())


@lru_cache
def get_settings() -> Settings:
    return Settings()
