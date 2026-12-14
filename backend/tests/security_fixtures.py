"""Fixtures for API tests: data is shared with the app and rolled back after each test."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.main import create_app
from app.modules.identity.notifications import get_notifier
from tests.factories import PASSWORD, make_gym, make_user


class Outbox:
    def __init__(self):
        self.messages: list[tuple[str, str, str]] = []  # (email, path, token)

    def send_link(self, email: str, subject: str, path: str, token: str) -> None:
        self.messages.append((email, path, token))

    def token_for(self, email: str) -> str:
        return [token for to, _, token in self.messages if to == email][-1]


@pytest.fixture
def connection(database):
    with database.connect() as conn:
        transaction = conn.begin()
        yield conn
        transaction.rollback()


@pytest.fixture
def db(connection):
    with Session(connection, join_transaction_mode="create_savepoint") as session:
        yield session


@pytest.fixture
def outbox():
    return Outbox()


@pytest.fixture
def api_app(connection, outbox):
    app = create_app()

    def request_session():
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session

    app.dependency_overrides[get_session] = request_session
    app.dependency_overrides[get_notifier] = lambda: outbox
    return app


@pytest.fixture
def anonymous(api_app):
    return TestClient(api_app)


@pytest.fixture
def sign_in(api_app, db):
    """Returns a new, separately-cookied client signed in as the given account."""

    def _sign_in(email: str, password: str = PASSWORD) -> TestClient:
        db.commit()  # make the test's data visible to the request's session
        client = TestClient(api_app)
        response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        return client

    return _sign_in


@pytest.fixture
def gym(db):
    result = make_gym(db, "iron-house")
    db.commit()
    return result


@pytest.fixture
def other_gym(db):
    result = make_gym(db, "other-gym")
    db.commit()
    return result


@pytest.fixture
def platform_admin(db, sign_in):
    make_user(db, "root@platform.example.com", is_platform_admin=True)
    return sign_in("root@platform.example.com")
