"""Tests run against a real PostgreSQL, in a separate `<db>_test` database.

The test database is dropped and rebuilt through the Alembic migrations on every run,
so the migrations themselves are under test.
"""

import os
from pathlib import Path

# Must happen before the application reads its settings.
_base_name = os.environ.get("GYMFLOW_DB_NAME", "gymflow")
os.environ["GYMFLOW_DB_NAME"] = _base_name.removesuffix("_test") + "_test"
os.environ["GYMFLOW_ENVIRONMENT"] = "test"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.session import get_engine  # noqa: E402
from app.main import create_app  # noqa: E402

ALEMBIC_INI = Path(__file__).parents[1] / "alembic.ini"


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    return Config(str(ALEMBIC_INI))


@pytest.fixture(scope="session")
def database(alembic_config):
    url = get_settings().database_url
    assert url.database.endswith("_test"), "refusing to drop a non-test database"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    quoted = admin.dialect.identifier_preparer.quote(url.database)
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {quoted} WITH (FORCE)"))
        connection.execute(text(f"CREATE DATABASE {quoted}"))
    admin.dispose()

    command.upgrade(alembic_config, "head")
    yield get_engine()
    get_engine().dispose()


@pytest.fixture
def session(database):
    """A session whose changes, including commits, are rolled back after the test."""
    with database.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as db_session:
            yield db_session
        transaction.rollback()


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client
