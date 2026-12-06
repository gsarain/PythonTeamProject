import os

os.environ.setdefault("JWT_SECRET", "test-secret-not-for-production-0123456789")
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://subcancel:subcancel@localhost:5432/subcancel_test",
)

from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from alembic import command
from app.db import get_db
from app.main import create_app
from app.services.planner import Plan, PlannedStep, Planner, StepAction, get_planner

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = os.environ["DATABASE_URL"]
    eng = create_engine(url)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["database_url"] = url
    command.upgrade(cfg, "head")  # exercises the real migration, trigger included
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    """Each test runs in an outer transaction that is rolled back afterwards."""
    connection = engine.connect()
    outer = connection.begin()
    session = Session(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    yield session
    session.close()
    outer.rollback()
    connection.close()


def default_plan() -> Plan:
    return Plan(
        steps=[
            PlannedStep(
                action=StepAction.NAVIGATE,
                description="Open the account page",
                target="https://www.netflix.com/account",
                irreversible=False,
            ),
            PlannedStep(
                action=StepAction.SIGN_IN,
                description="Ensure the user is signed in",
                irreversible=False,
            ),
            PlannedStep(
                action=StepAction.LOCATE,
                description="Find the Cancel Membership button",
                target="Cancel Membership",
                irreversible=False,
            ),
            PlannedStep(
                action=StepAction.CANCEL_SUBSCRIPTION,
                description="Click Finish Cancellation",
                target="Finish Cancellation",
                irreversible=True,
            ),
            PlannedStep(
                action=StepAction.VERIFY,
                description="Confirm the end date is shown",
                irreversible=False,
            ),
        ]
    )


def fake_response(plan: Plan | None, stop_reason: str = "end_turn") -> SimpleNamespace:
    return SimpleNamespace(stop_reason=stop_reason, parsed_output=plan)


@pytest.fixture
def anthropic_client() -> MagicMock:
    """Stands in for anthropic.Anthropic; no network calls are made."""
    client = MagicMock()
    client.beta.messages.parse.return_value = fake_response(default_plan())
    return client


@pytest.fixture
def planner(anthropic_client: MagicMock) -> Planner:
    return Planner(anthropic_client, "claude-opus-5-5")


@pytest.fixture
def client(db: Session, planner: Planner) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_planner] = lambda: planner
    with TestClient(app) as c:
        yield c


@pytest.fixture
def make_user(client: TestClient) -> Callable[..., dict[str, str]]:
    def _make(
        email: str = "alice@example.com", password: str = "correct-horse-1"
    ) -> dict[str, str]:
        resp = client.post("/auth/signup", json={"email": email, "password": password})
        assert resp.status_code == 201, resp.text
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}

    return _make


@pytest.fixture
def auth_headers(make_user: Callable[..., dict[str, str]]) -> dict[str, str]:
    return make_user()
