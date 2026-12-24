"""Builds the application's parts once and wires them together."""

from dataclasses import dataclass, field

import httpx

from app.config import Settings
from app.connectors.base import TicketConnector
from app.connectors.jira import JiraTickets
from app.connectors.mock import MockHR, MockIdentity, MockTickets, MockTraining
from app.connectors.router import TicketRouter
from app.evidence import EvidenceLog
from app.mocks.api import Outages, create_mock_app
from app.mocks.database import MockDatabase
from app.scenario import Clock, Scenario
from app.service import OnboardingService


@dataclass
class Container:
    settings: Settings
    clock: Clock
    outages: Outages
    database: MockDatabase
    evidence: EvidenceLog
    tickets: TicketRouter
    service: OnboardingService
    scenario: Scenario
    clients: list[httpx.AsyncClient] = field(default_factory=list)

    async def close(self) -> None:
        for client in self.clients:
            await client.aclose()


def build_container(settings: Settings, jira: TicketConnector | None = None) -> Container:
    clock, outages = Clock(), Outages()
    database = MockDatabase(settings.data_dir)
    database.reset()
    evidence = EvidenceLog(settings.data_dir / "evidence.sqlite", clock.now)
    evidence.clear()

    if settings.mock_base_url:
        mocks = httpx.AsyncClient(base_url=settings.mock_base_url, timeout=settings.http_timeout_seconds)
    else:
        transport = httpx.ASGITransport(app=create_mock_app(database, outages, clock.now))
        mocks = httpx.AsyncClient(transport=transport, base_url="http://mock-systems")
    clients = [mocks]

    if jira is None and settings.jira_configured:
        jira_client = JiraTickets.build_client(
            settings.jira_base_url,
            settings.jira_email,
            settings.jira_api_token.get_secret_value(),
            settings.http_timeout_seconds,
        )
        clients.append(jira_client)
        jira = JiraTickets(jira_client, settings.jira_project_key)

    tickets = TicketRouter(MockTickets(mocks), jira, settings.tickets_backend, outages)
    service = OnboardingService(MockHR(mocks), MockIdentity(mocks), MockTraining(mocks), tickets, evidence, clock.now)
    return Container(
        settings=settings,
        clock=clock,
        outages=outages,
        database=database,
        evidence=evidence,
        tickets=tickets,
        service=service,
        scenario=Scenario(database, clock, outages, evidence),
        clients=clients,
    )
