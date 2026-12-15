from datetime import timedelta

import pytest
from sqlalchemy import select

from app.modules.identity.models import AccountToken
from app.modules.identity.service import now
from tests.factories import PASSWORD

TENANTS = "/api/v1/platform/tenants"
ACCEPT = "/api/v1/auth/invitations/accept"
ME = "/api/v1/auth/me"
NEW_PASSWORD = "a brand new long password"
OWNER = "boss@new-gym.example.com"


def create_gym(platform_admin, slug="new-gym", email=OWNER) -> str:
    response = platform_admin.post(
        TENANTS,
        json={"name": "New Gym", "slug": slug, "owner": {"email": email, "full_name": "Boss"}},
    )
    assert response.status_code == 201, response.text
    assert response.json()["data"]["status"] == "pending"
    return response.json()["data"]["id"]


def accept(client, token, password=NEW_PASSWORD):
    body = {"token": token} | ({"password": password} if password else {})
    return client.post(ACCEPT, json=body)


def test_onboarding_a_gym_from_creation_to_first_use(platform_admin, anonymous, sign_in, outbox):
    tenant_id = create_gym(platform_admin)
    token = outbox.token_for(OWNER)

    assert accept(anonymous, token, None).json()["error"]["code"] == "password_required"
    assert accept(anonymous, token).status_code == 204
    assert accept(anonymous, token).json()["error"]["code"] == "invalid_token"

    owner = sign_in(OWNER, NEW_PASSWORD)
    pending = owner.get(f"/api/v1/tenants/{tenant_id}")
    assert pending.json()["error"]["code"] == "tenant_unavailable"

    assert platform_admin.post(f"{TENANTS}/{tenant_id}/activate").status_code == 200
    assert owner.get(f"/api/v1/tenants/{tenant_id}").status_code == 200

    # There is somewhere to register members from the start: one branch, named after the gym.
    branches = owner.get(f"/api/v1/tenants/{tenant_id}/branches").json()["data"]
    first = [(b["name"], b["code"], b["status"]) for b in branches]
    assert first == [("New Gym", "MAIN", "active")]


def test_suspension_blocks_access_and_reactivation_restores_it(platform_admin, sign_in, gym):
    owner = sign_in(gym.email("owner"))
    base = f"{TENANTS}/{gym.tenant.id}"

    assert platform_admin.post(f"{base}/suspend").status_code == 200
    assert owner.get(gym.url).status_code == 403
    assert owner.get(f"{gym.url}/users").status_code == 403

    assert platform_admin.post(f"{base}/activate").status_code == 200
    assert owner.get(gym.url).status_code == 200


@pytest.mark.parametrize(
    ("steps", "refused"),
    [
        ([], "suspend"),  # pending gyms cannot be suspended
        (["activate"], "activate"),
        (["deactivate"], "activate"),  # deactivation is final
        (["activate", "suspend", "deactivate"], "suspend"),
    ],
)
def test_invalid_status_transitions_are_refused(platform_admin, steps, refused):
    base = f"{TENANTS}/{create_gym(platform_admin)}"
    for step in steps:
        assert platform_admin.post(f"{base}/{step}").status_code == 200

    response = platform_admin.post(f"{base}/{refused}")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_transition"


def test_duplicate_slug_creates_nothing_and_sends_nothing(platform_admin, outbox, gym):
    response = platform_admin.post(
        TENANTS,
        json={"name": "Copy", "slug": "iron-house", "owner": {"email": OWNER, "full_name": "B"}},
    )

    assert response.json()["error"]["code"] == "slug_taken"
    assert outbox.messages == []


def test_platform_endpoints_need_a_platform_admin(sign_in, anonymous, gym):
    owner = sign_in(gym.email("owner"))

    assert anonymous.get(TENANTS).status_code == 401
    assert owner.get(TENANTS).status_code == 403
    assert owner.post(f"{TENANTS}/{gym.tenant.id}/suspend").status_code == 403


def test_platform_admin_has_no_access_to_gym_data(platform_admin, gym):
    assert platform_admin.get(f"{gym.url}/users").status_code == 404


def test_deactivating_an_account_ends_its_sessions_everywhere(
    platform_admin, sign_in, anonymous, gym
):
    email = gym.email("owner")
    owner = sign_in(email)
    url = "/api/v1/platform/accounts"

    assert platform_admin.post(f"{url}/deactivate", json={"email": email}).status_code == 204
    assert owner.get(ME).status_code == 401
    login = {"email": email, "password": PASSWORD}
    assert anonymous.post("/api/v1/auth/login", json=login).status_code == 401

    assert platform_admin.post(f"{url}/activate", json={"email": email}).status_code == 204
    assert anonymous.post("/api/v1/auth/login", json=login).status_code == 200


def invite(client, gym, email, role="receptionist"):
    return client.post(
        f"{gym.url}/users",
        json={"email": email, "full_name": "New Person", "roles": [{"role": role}]},
    )


def test_existing_account_joins_another_gym_without_its_password_changing(
    sign_in, anonymous, outbox, gym, other_gym
):
    email = other_gym.email("trainer")
    owner = sign_in(gym.email("owner"))

    existing = invite(owner, gym, email)
    fresh = invite(owner, gym, "fresh@example.com")
    # The inviter cannot tell an existing account from a new one.
    assert existing.json()["data"].keys() == fresh.json()["data"].keys()
    assert existing.json()["data"]["status"] == fresh.json()["data"]["status"] == "invited"
    assert existing.json()["data"]["full_name"] == "New Person"

    # A link holder must not be able to take over the existing account.
    assert accept(anonymous, outbox.token_for(email), "attacker password 1").status_code == 204
    person = sign_in(email, PASSWORD)
    assert len(person.get(ME).json()["data"]["gyms"]) == 2


def test_inviting_the_same_person_twice_is_refused(sign_in, gym):
    response = invite(sign_in(gym.email("owner")), gym, gym.email("trainer"))

    assert response.json()["error"]["code"] == "user_exists"


def test_resending_replaces_the_link_and_expiry_is_enforced(sign_in, anonymous, outbox, db, gym):
    owner = sign_in(gym.email("owner"))
    user_id = invite(owner, gym, "new@example.com").json()["data"]["id"]
    first = outbox.token_for("new@example.com")

    assert owner.post(f"{gym.url}/users/{user_id}/resend-invitation").status_code == 202
    second = outbox.token_for("new@example.com")
    assert accept(anonymous, first).status_code == 400

    live = db.scalars(select(AccountToken).where(AccountToken.used_at.is_(None))).one()
    live.expires_at = now() - timedelta(seconds=1)
    db.commit()
    assert accept(anonymous, second).status_code == 400


def test_deactivating_an_invited_user_revokes_the_invitation(sign_in, anonymous, outbox, gym):
    owner = sign_in(gym.email("owner"))
    url = f"{gym.url}/users/{invite(owner, gym, 'new@example.com').json()['data']['id']}"
    token = outbox.token_for("new@example.com")

    assert owner.post(f"{url}/deactivate").status_code == 200
    assert accept(anonymous, token).status_code == 400
    # Reactivating someone who never accepted does not make them active.
    assert owner.post(f"{url}/activate").json()["data"]["status"] == "invited"


def test_expired_owner_invitation_can_be_sent_again(platform_admin, anonymous, outbox):
    tenant_id = create_gym(platform_admin)
    url = f"{TENANTS}/{tenant_id}/owner-invitations"
    first = outbox.token_for(OWNER)

    assert platform_admin.post(url, json={"email": OWNER, "full_name": "Boss"}).status_code == 202

    assert accept(anonymous, first).status_code == 400
    assert accept(anonymous, outbox.token_for(OWNER)).status_code == 204
