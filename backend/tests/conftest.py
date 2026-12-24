import pytest

from app.config import Settings
from app.connectors.jira import JiraTickets
from app.container import build_container
from tests.fake_jira import FakeJira

JORDAN, ALEX, CASEY = "H-10482", "H-10495", "H-10501"


@pytest.fixture
def settings(tmp_path) -> Settings:
    """Settings that never read the real .env file or reach a real system."""
    return Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        static_dir=tmp_path / "no-ui",
        tickets_backend="mock",
        jira_base_url="",
        jira_email="",
        jira_api_token="",
        allowed_hosts="testserver",
        gcp_project="example-project",
        gcp_allowed_projects="example-project",
    )


@pytest.fixture
async def container(settings):
    built = build_container(settings)
    yield built
    await built.close()


@pytest.fixture
def fake_jira() -> FakeJira:
    return FakeJira()


@pytest.fixture
async def jira_container(settings, fake_jira):
    client = fake_jira.client()
    built = build_container(settings, jira=JiraTickets(client, "IT"))
    built.tickets.use("jira")
    yield built
    await client.aclose()
    await built.close()


@pytest.fixture
def play(container):
    """Run demo steps in order, the way the presenter would."""

    async def run(*steps: str) -> None:
        for step in steps:
            state = None
            if step == "ledger_confirmed":
                state = (await container.service.snapshot(JORDAN)).permissions[0].state
            container.scenario.run(step, state)

    return run
