"""Sign-in, sessions and the password lifecycle."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, UnauthorizedError
from app.modules.identity.models import (
    AccountToken,
    TokenPurpose,
    User,
    UserSession,
    UserStatus,
)
from app.modules.identity.notifications import Notifier
from app.modules.identity.security import hash_password, hash_token, new_token, verify_password

security_log = logging.getLogger("app.security")

_LAST_SEEN_RESOLUTION = timedelta(seconds=60)


def now() -> datetime:
    return datetime.now(UTC)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def find_user_by_email(session: Session, email: str, *, lock: bool = False) -> User | None:
    query = select(User).where(User.email == normalize_email(email))
    if lock:
        query = query.with_for_update()
    return session.scalars(query).one_or_none()


def log_event(
    event: str, user_id: uuid.UUID | None = None, tenant_id: uuid.UUID | None = None
) -> None:
    security_log.info(event, extra={"event": event, "user_id": user_id, "tenant_id": tenant_id})


# --- sign-in and sessions ----------------------------------------------------------------


def check_credentials(session: Session, email: str, password: str) -> User:
    """The user, once the password is right. One place for the lockout, whoever is signing in.
    All failures look the same to the caller. Does not commit on success."""
    settings = get_settings()
    # The row lock makes parallel guesses take turns, so the failure count cannot be bypassed.
    user = find_user_by_email(session, email, lock=True)
    locked = bool(user and user.locked_until and user.locked_until > now())
    valid = verify_password(user.password_hash if user else None, password)

    if user is None or locked or user.status != UserStatus.ACTIVE or not valid:
        if user and not locked and not valid:
            user.failed_login_count += 1
            if user.failed_login_count >= settings.login_max_failures:
                user.locked_until = now() + timedelta(minutes=settings.login_lockout_minutes)
                user.failed_login_count = 0
                log_event("account_locked", user.id)
        user_id = user.id if user else None
        session.commit()
        log_event("login_failed", user_id)
        raise UnauthorizedError("Invalid email or password.", code="invalid_credentials")

    user.failed_login_count = 0
    user.locked_until = None
    return user


def login(session: Session, email: str, password: str) -> tuple[User, str]:
    """Returns the user and a new session token. All failures look the same to the caller."""
    settings = get_settings()
    user = check_credentials(session, email, password)
    token = new_token()
    session.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=now() + timedelta(hours=settings.session_absolute_hours),
            last_seen_at=now(),
        )
    )
    session.commit()
    log_event("login_succeeded", user.id)
    return user, token


def authenticate(session: Session, token: str) -> tuple[User, UserSession] | None:
    """The user and session for a token, or None if it is unknown, expired, idle or revoked."""
    row = session.execute(
        select(User, UserSession)
        .join(UserSession, UserSession.user_id == User.id)
        .where(UserSession.token_hash == hash_token(token))
    ).one_or_none()
    if row is None:
        return None
    user, user_session = row
    idle_limit = timedelta(minutes=get_settings().session_idle_minutes)
    current = now()
    if (
        user_session.revoked_at is not None
        or user_session.expires_at <= current
        or user_session.last_seen_at + idle_limit <= current
        or user.status != UserStatus.ACTIVE
    ):
        return None
    if current - user_session.last_seen_at >= _LAST_SEEN_RESOLUTION:
        user_session.last_seen_at = current
        session.commit()
    return user, user_session


def revoke_sessions(session: Session, user_id: uuid.UUID, *, keep: uuid.UUID | None = None) -> None:
    """Does not commit."""
    query = update(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
    )
    if keep:
        query = query.where(UserSession.id != keep)
    session.execute(query.values(revoked_at=now()))


def logout(session: Session, user_session: UserSession) -> None:
    user_id = user_session.user_id
    user_session.revoked_at = now()
    session.commit()
    log_event("logout", user_id)


# --- one-time tokens ---------------------------------------------------------------------


def revoke_tokens(
    session: Session,
    purpose: TokenPurpose,
    *,
    user_id: uuid.UUID | None = None,
    membership_id: uuid.UUID | None = None,
) -> None:
    """Marks outstanding tokens as used. Does not commit."""
    assert user_id or membership_id
    query = update(AccountToken).where(
        AccountToken.purpose == purpose, AccountToken.used_at.is_(None)
    )
    if user_id:
        query = query.where(AccountToken.user_id == user_id)
    if membership_id:
        query = query.where(AccountToken.membership_id == membership_id)
    session.execute(query.values(used_at=now()))


def issue_token(
    session: Session,
    user_id: uuid.UUID,
    purpose: TokenPurpose,
    ttl: timedelta,
    membership_id: uuid.UUID | None = None,
) -> str:
    """Does not commit. Send the returned token only after committing."""
    token = new_token()
    session.add(
        AccountToken(
            user_id=user_id,
            membership_id=membership_id,
            purpose=purpose,
            token_hash=hash_token(token),
            expires_at=now() + ttl,
        )
    )
    return token


def peek_token(session: Session, token: str, purpose: TokenPurpose) -> AccountToken:
    """Finds a token without locking it, to learn which rows must be locked first.

    Writers lock the owner (gym or account) before its tokens; doing the same here
    avoids deadlocks. Validity is only decided by consume_token.
    """
    record = session.scalars(
        select(AccountToken).where(
            AccountToken.token_hash == hash_token(token), AccountToken.purpose == purpose
        )
    ).one_or_none()
    if record is None:
        raise invalid_link()
    return record


def consume_token(session: Session, token: str, purpose: TokenPurpose) -> AccountToken:
    """Locks and spends a token. Does not commit, so a later failure leaves it usable."""
    record = session.scalars(
        select(AccountToken)
        .where(AccountToken.token_hash == hash_token(token), AccountToken.purpose == purpose)
        .with_for_update()
        .execution_options(populate_existing=True)  # re-read after waiting for the lock
    ).one_or_none()
    if record is None or record.used_at is not None or record.expires_at <= now():
        raise invalid_link()
    record.used_at = now()
    return record


def invalid_link() -> AppError:
    return AppError("This link is invalid or has expired.", code="invalid_token")


# --- passwords and account status --------------------------------------------------------


def change_password(
    session: Session, user: User, current_session: UserSession, current: str, new: str
) -> None:
    if not verify_password(user.password_hash, current):
        raise AppError("The current password is incorrect.", code="invalid_current_password")
    user_id = user.id
    user.password_hash = hash_password(new)
    user.credentials_changed_at = now()
    revoke_sessions(session, user_id, keep=current_session.id)
    revoke_tokens(session, TokenPurpose.PASSWORD_RESET, user_id=user_id)
    session.commit()
    log_event("password_changed", user_id)


def request_password_reset(session: Session, notifier: Notifier, email: str) -> None:
    """Silent when there is no eligible account, so it cannot be used to discover accounts."""
    user = find_user_by_email(session, email, lock=True)
    if user is None or user.password_hash is None or user.status != UserStatus.ACTIVE:
        session.commit()
        return
    revoke_tokens(session, TokenPurpose.PASSWORD_RESET, user_id=user.id)
    ttl = timedelta(minutes=get_settings().password_reset_ttl_minutes)
    token = issue_token(session, user.id, TokenPurpose.PASSWORD_RESET, ttl)
    recipient = user.email
    session.commit()
    notifier.send_link(recipient, "Password reset", "reset-password", token)


def confirm_password_reset(session: Session, token: str, new_password: str) -> None:
    owner_id = peek_token(session, token, TokenPurpose.PASSWORD_RESET).user_id
    user = session.get_one(User, owner_id, with_for_update=True)
    consume_token(session, token, TokenPurpose.PASSWORD_RESET)
    if user.status != UserStatus.ACTIVE:
        raise invalid_link()
    user_id = user.id
    user.password_hash = hash_password(new_password)
    user.credentials_changed_at = now()
    user.failed_login_count = 0
    user.locked_until = None
    revoke_sessions(session, user_id)
    session.commit()
    log_event("password_reset", user_id)


def set_account_status(session: Session, user: User, status: UserStatus) -> None:
    """Platform-wide: affects the account in every gym."""
    user_id = user.id
    user.status = status
    if status == UserStatus.INACTIVE:
        revoke_sessions(session, user_id)
        revoke_tokens(session, TokenPurpose.PASSWORD_RESET, user_id=user_id)
    session.commit()
    log_event(f"account_{status}", user_id)


def create_platform_admin(session: Session, email: str, full_name: str, password: str) -> None:
    """Used by the command line only. Never changes an existing account's password."""
    user = find_user_by_email(session, email, lock=True)
    if user is None:
        user = User(
            email=normalize_email(email),
            full_name=full_name,
            password_hash=hash_password(password),
        )
        session.add(user)
    elif user.password_hash is None:
        user.password_hash = hash_password(password)
    user.is_platform_admin = True
    session.commit()
    log_event("platform_admin_granted", user.id)
