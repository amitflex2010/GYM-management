"""Rules that only fail under parallel requests, so these use real committed transactions."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.access import service as access
from app.modules.access.permissions import Role
from app.modules.identity import service as identity
from app.modules.identity.models import User
from tests.factories import make_gym, make_member, make_user


@pytest.fixture
def committed(database):
    yield database
    with database.begin() as connection:
        connection.execute(text("TRUNCATE tenants, users CASCADE"))


def test_two_owners_cannot_demote_each_other_at_the_same_time(committed):
    with Session(committed) as session:
        gym = make_gym(session, "race-gym")
        second = make_user(session, "second@race.example.com")
        second_id = make_member(session, gym.tenant, second, "gym_owner").id
        tenant_id = gym.tenant.id
        first = gym.members["owner"]
        pairs = [(first.user_id, second_id), (second.id, first.id)]
        session.commit()

    barrier = Barrier(2)

    def demote(pair) -> str:
        actor_id, target_id = pair
        with Session(committed) as session:
            actor = session.get_one(User, actor_id)
            context = access.resolve_context(session, actor, tenant_id)
            barrier.wait(timeout=10)  # both have passed their first permission check
            try:
                access.set_roles(session, context, target_id, [access.Grant(Role.TRAINER, None)])
            except AppError as error:
                return error.code
        return "changed"

    with ThreadPoolExecutor(2) as pool:
        results = sorted(pool.map(demote, pairs))

    # One wins; the other finds it is no longer an owner.
    assert results == ["changed", "forbidden"]
    with Session(committed) as session:
        owners = session.scalar(
            text("SELECT count(*) FROM role_assignments WHERE role='gym_owner'")
        )
        assert owners == 1


def test_one_reset_link_cannot_be_used_twice_in_parallel(committed):
    sent = []

    class Capture:
        def send_link(self, email, subject, path, token):
            sent.append(token)

    with Session(committed) as session:
        make_user(session, "twice@race.example.com")
        session.commit()
        identity.request_password_reset(session, Capture(), "twice@race.example.com")

    barrier = Barrier(2)

    def confirm(password) -> str:
        with Session(committed) as session:
            barrier.wait(timeout=10)
            try:
                identity.confirm_password_reset(session, sent[0], password)
            except AppError as error:
                return error.code
        return "changed"

    with ThreadPoolExecutor(2) as pool:
        results = sorted(pool.map(confirm, ["first new password", "second new password"]))

    assert results == ["changed", "invalid_token"]
