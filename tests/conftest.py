"""Shared test setup. Tests use a SEPARATE database (ledgerlock_test),
so your real data is never touched."""
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg2://ledger:ledgerpass@localhost:5432/ledgerlock_test",
)
# Must be set BEFORE the app is imported, so the app uses the test database.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

from app import models  # noqa: E402,F401
from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

assert (engine.url.database or "").endswith(
    "_test"
), "Refusing to run tests on a database whose name does not end in _test"


def _ensure_database() -> None:
    url = make_url(TEST_DATABASE_URL)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}
        )
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session")
def _schema():
    _ensure_database()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def client(_schema):
    """A test client with empty tables for every test."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE audit_log, reconciliation_results, "
                "gateway_transactions, bank_transactions RESTART IDENTITY CASCADE"
            )
        )
    with TestClient(app) as c:
        yield c