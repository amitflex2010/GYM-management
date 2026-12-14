import logging
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.modules.identity.models import AccountToken, User, UserSession
from app.modules.identity.notifications import LogNotifier
from app.modules.identity.service import create_platform_admin, now
from tests.factories import PASSWORD

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
RESET = "/api/v1/auth/password-reset"
NEW_PASSWORD = "a different long password"


def account(db, email: str) -> User:
    return db.scalars(select(User).where(User.email == email)).one()


def can_sign_in(client, email: str, password: str) -> bool:
    return client.post(LOGIN, json={"email": email, "password": password}).status_code == 200


def test_sign_in_sets_a_protected_cookie_and_reports_access(anonymous, db, gym):
    response = anonymous.post(
        LOGIN, json={"email": gym.email("owner").upper(), "password": PASSWORD}
    )

    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert response.headers["cache-control"] == "no-store"
    me = anonymous.get(ME).json()["data"]
    assert me["gyms"][0]["tenant"]["slug"] == "iron-house"
    assert "user:manage" in me["gyms"][0]["roles"][0]["permissions"]
    # Only a hash of the session token is stored.
    token = anonymous.cookies["gymflow_session"]
    assert db.scalars(select(UserSession.token_hash)).one() != token


def test_failures_do_not_reveal_which_part_was_wrong(anonymous, gym):
    wrong = anonymous.post(LOGIN, json={"email": gym.email("owner"), "password": "nope"})
    unknown = anonymous.post(LOGIN, json={"email": "who@example.com", "password": "nope"})

    for response in (wrong, unknown):
        assert response.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert anonymous.get(ME).status_code == 401


def test_repeated_failures_lock_the_account_for_a_while(anonymous, db, gym):
    email = gym.email("owner")
    for _ in range(get_settings().login_max_failures):
        assert not can_sign_in(anonymous, email, "wrong")

    assert not can_sign_in(anonymous, email, PASSWORD)

    db.expire_all()
    account(db, email).locked_until = now() - timedelta(seconds=1)
    db.commit()
    assert can_sign_in(anonymous, email, PASSWORD)


def test_sign_out_kills_the_session_even_if_the_cookie_is_replayed(api_app, sign_in, gym):
    client = sign_in(gym.email("owner"))
    stolen = client.cookies["gymflow_session"]

    assert client.post("/api/v1/auth/logout").status_code == 204

    replay = TestClient(api_app, cookies={"gymflow_session": stolen})
    assert replay.get(ME).status_code == 401


def test_expired_and_idle_sessions_are_refused(sign_in, db, gym):
    expired = sign_in(gym.email("owner"))
    idle = sign_in(gym.email("admin"))
    by_email = dict(
        db.execute(
            select(User.email, UserSession).join(UserSession, UserSession.user_id == User.id)
        ).all()
    )
    by_email[gym.email("owner")].expires_at = now() - timedelta(seconds=1)
    by_email[gym.email("admin")].last_seen_at = now() - timedelta(
        minutes=get_settings().session_idle_minutes + 1
    )
    db.commit()

    assert expired.get(ME).status_code == 401
    assert idle.get(ME).status_code == 401


def test_password_change_ends_other_sessions_only(sign_in, anonymous, gym):
    email = gym.email("owner")
    current, other = sign_in(email), sign_in(email)
    url = "/api/v1/auth/change-password"

    wrong = current.post(url, json={"current_password": "x", "new_password": NEW_PASSWORD})
    assert wrong.json()["error"]["code"] == "invalid_current_password"

    changed = current.post(url, json={"current_password": PASSWORD, "new_password": NEW_PASSWORD})
    assert changed.status_code == 204
    assert current.get(ME).status_code == 200
    assert other.get(ME).status_code == 401
    assert not can_sign_in(anonymous, email, PASSWORD)
    assert can_sign_in(anonymous, email, NEW_PASSWORD)


def test_short_password_is_rejected_without_being_echoed(sign_in, gym):
    client = sign_in(gym.email("owner"))

    response = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "tooshort1"},
    )

    assert response.status_code == 422
    assert "tooshort1" not in response.text


def test_password_reset_is_single_use_and_ends_sessions(sign_in, anonymous, outbox, gym):
    email = gym.email("owner")
    old_session = sign_in(email)

    assert anonymous.post(f"{RESET}/request", json={"email": email}).status_code == 202
    body = {"token": outbox.token_for(email), "new_password": NEW_PASSWORD}
    assert anonymous.post(f"{RESET}/confirm", json=body).status_code == 204

    assert old_session.get(ME).status_code == 401
    assert can_sign_in(anonymous, email, NEW_PASSWORD)
    again = anonymous.post(f"{RESET}/confirm", json=body)
    assert again.json()["error"]["code"] == "invalid_token"


def test_reset_request_for_unknown_account_looks_the_same_and_sends_nothing(anonymous, outbox, gym):
    response = anonymous.post(f"{RESET}/request", json={"email": "who@example.com"})

    assert response.status_code == 202
    assert outbox.messages == []


def test_only_the_newest_unexpired_reset_link_works(anonymous, db, outbox, gym):
    email = gym.email("owner")
    anonymous.post(f"{RESET}/request", json={"email": email})
    first = outbox.token_for(email)
    anonymous.post(f"{RESET}/request", json={"email": email})
    second = outbox.token_for(email)

    def confirm(token):
        body = {"token": token, "new_password": NEW_PASSWORD}
        return anonymous.post(f"{RESET}/confirm", json=body).status_code

    assert confirm(first) == 400
    live = db.scalars(select(AccountToken).where(AccountToken.used_at.is_(None))).one()
    live.expires_at = now() - timedelta(seconds=1)
    db.commit()
    assert confirm(second) == 400


def test_cross_site_writes_are_refused(anonymous, gym):
    body = {"email": gym.email("owner"), "password": PASSWORD}

    def status(origin):
        return anonymous.post(LOGIN, json=body, headers={"Origin": origin}).status_code

    assert status("http://evil.example.com") == 403
    assert status("null") == 403
    assert status("http://localhost:3000") == 403  # same site, different application
    assert status(get_settings().frontend_url) == 200
    assert status("http://testserver") == 200  # same host as the API, e.g. /docs


def test_links_are_never_logged_in_production(monkeypatch, caplog):
    monkeypatch.setattr(get_settings(), "environment", "production")

    with caplog.at_level(logging.DEBUG):
        LogNotifier().send_link("a@example.com", "Password reset", "reset-password", "s3cret")

    assert "s3cret" not in caplog.text


def test_platform_admin_bootstrap_never_overwrites_a_password(db):
    create_platform_admin(db, "Root@Example.com", "Root", "first password 123")
    original = account(db, "root@example.com").password_hash

    create_platform_admin(db, "root@example.com", "Root", "second password 123")

    user = account(db, "root@example.com")
    assert user.is_platform_admin and user.password_hash == original
