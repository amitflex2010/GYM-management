"""Member registration, duplicates, lifecycle, search, files and boundaries (Sprint 4)."""

import datetime as dt
import uuid

import pytest
from sqlalchemy import insert, select

from app.modules.configuration.models import LookupValue
from app.modules.members.models import Member
from app.modules.members.service import normalize_phone

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50
PDF = b"%PDF-1.7\n" + b"0" * 50


def person(gym, name="Asha Rao", phone="+919876543210", branch=None, **more) -> dict:
    branch = branch or gym.north
    return {"full_name": name, "phone": phone, "home_branch_id": str(branch.id), **more}


def register(client, gym, **values) -> dict:
    response = client.post(f"{gym.url}/members", json=person(gym, **values))
    assert response.status_code == 201, response.text
    return response.json()["data"]


def listing(client, gym, **params) -> list[str]:
    response = client.get(f"{gym.url}/members", params=params)
    assert response.status_code == 200, response.text
    return [m["full_name"] for m in response.json()["data"]]


def set_status(client, gym, member, status, reason=None):
    url = f"{gym.url}/members/{member['id']}/status"
    return client.post(url, json={"status": status, "reason": reason})


@pytest.fixture
def owner(sign_in, gym):
    return sign_in(gym.email("owner"))


@pytest.fixture
def receptionist(sign_in, gym):
    return sign_in(gym.email("receptionist"))


# --- registration and duplicates ---------------------------------------------------------


def test_registration_numbers_members_per_gym(owner, sign_in, gym, other_gym):
    first = register(owner, gym, email="Asha@Example.com")
    second = register(owner, gym, name="Bela", phone="+919000000002")
    elsewhere = register(sign_in(other_gym.email("owner")), other_gym)

    assert (first["code"], second["code"], elsewhere["code"]) == ("M000001", "M000002", "M000001")
    assert first["email"] == "asha@example.com"
    assert first["status"] == "active"
    assert first["joined_on"]


@pytest.mark.parametrize(
    ("raw", "country", "expected"),
    [
        ("98765 43210", "IN", "+919876543210"),
        ("+91 (987) 654-3210", None, "+919876543210"),
        ("+91 98765 43210", "US", "+919876543210"),
        ("98765-43210", None, "9876543210"),
    ],
)
def test_phone_numbers_have_one_spelling(raw, country, expected):
    assert normalize_phone(raw, country) == expected


@pytest.mark.parametrize("field", ["phone", "email"])
def test_repeated_phone_or_email_is_blocked(owner, gym, field):
    owner.patch(f"{gym.url}/profile", json={"country_code": "IN"})
    register(owner, gym, email="asha@example.com")
    other = {"name": "Other", "phone": "+919000000009"}
    other |= {"phone": "098765 43210"} if field == "phone" else {"email": "ASHA@example.com"}

    response = owner.post(f"{gym.url}/members", json=person(gym, **other))

    error = response.json()["error"]
    assert (response.status_code, error["code"]) == (409, "duplicate_member")
    assert error["details"][0]["field"] == field
    assert "M000001" in error["message"]


def test_same_name_and_birth_date_warns_until_confirmed(owner, gym):
    register(owner, gym, date_of_birth="1990-05-01")
    again = person(gym, name="asha rao", phone="+919000000002", date_of_birth="1990-05-01")

    warned = owner.post(f"{gym.url}/members", json=again)
    confirmed = owner.post(f"{gym.url}/members", json=again | {"confirm_possible_duplicate": True})

    assert warned.json()["error"]["code"] == "possible_duplicate"
    assert confirmed.status_code == 201


def test_duplicate_message_does_not_reveal_members_of_other_branches(owner, receptionist, gym):
    register(owner, gym, name="Hidden Person", branch=gym.south)

    response = receptionist.post(f"{gym.url}/members", json=person(gym))

    assert response.json()["error"]["code"] == "duplicate_member"
    assert "Hidden" not in response.text and "M000001" not in response.text


@pytest.mark.parametrize(
    "change",
    [
        {"full_name": "  "},
        {"phone": "abc"},
        {"email": "not-an-email"},
        {"date_of_birth": "2999-01-01"},
        {"date_of_birth": "1800-01-01"},
        {"gender": "x"},
        {"status": "suspended"},
        {"member_number": 7},
        {"tenant_id": str(uuid.uuid4())},
    ],
)
def test_invalid_registrations_are_refused(owner, gym, change):
    response = owner.post(f"{gym.url}/members", json=person(gym) | change)

    assert response.status_code in (400, 403, 422), response.text
    assert listing(owner, gym) == []


def test_members_cannot_join_an_inactive_or_foreign_branch(owner, gym, other_gym):
    foreign = owner.post(f"{gym.url}/members", json=person(gym, branch=other_gym.north))
    assert foreign.status_code == 404

    owner.post(f"{gym.url}/branches/{gym.north.id}/deactivate")
    closed = owner.post(f"{gym.url}/members", json=person(gym))
    assert closed.json()["error"]["code"] == "branch_inactive"


# --- profile, lifecycle and history ------------------------------------------------------


def test_edits_are_recorded_by_field_name_only(receptionist, gym):
    member = register(receptionist, gym)
    url = f"{gym.url}/members/{member['id']}"

    changes = {"city": "Pune", "emergency_contact_name": "Ravi", "full_name": "Asha Rao"}
    assert receptionist.patch(url, json=changes).status_code == 200
    assert receptionist.patch(url, json=changes).status_code == 200  # no change, no entry

    events = receptionist.get(f"{url}/history").json()["data"]
    assert [e["event"] for e in events] == ["updated", "registered"]
    assert events[0]["changed_fields"] == ["city", "emergency_contact_name"]
    assert events[0]["actor_name"] == gym.email("receptionist")
    assert "Pune" not in str(events)


def test_update_cannot_take_another_members_phone_or_clear_it(owner, gym):
    register(owner, gym)
    other = register(owner, gym, name="Bela", phone="+919000000002")
    url = f"{gym.url}/members/{other['id']}"

    taken = owner.patch(url, json={"phone": "+919876543210"})
    assert taken.json()["error"]["code"] == "duplicate_member"
    assert owner.patch(url, json={"phone": None}).status_code == 422
    assert owner.patch(url, json={"status": "inactive"}).status_code == 422


def test_full_lifecycle_is_audited(owner, gym):
    member = register(owner, gym, status="prospect")

    for status, reason in [
        ("active", None),
        ("suspended", "Unpaid damage"),
        ("active", None),
        ("inactive", "Moved away"),
        ("archived", None),
    ]:
        response = set_status(owner, gym, member, status, reason)
        assert response.status_code == 200, response.text

    url = f"{gym.url}/members/{member['id']}"
    assert listing(owner, gym) == []  # hidden by default
    assert listing(owner, gym, status="archived") == ["Asha Rao"]
    assert owner.patch(url, json={"city": "X"}).json()["error"]["code"] == "member_archived"
    assert set_status(owner, gym, member, "active").json()["error"]["code"] == "invalid_transition"
    assert set_status(owner, gym, member, "inactive").status_code == 200

    events = owner.get(f"{url}/history").json()["data"]
    assert len(events) == 7
    assert [e["to_status"] for e in events][::-1] == [
        "prospect",
        "active",
        "suspended",
        "active",
        "inactive",
        "archived",
        "inactive",
    ]
    assert "Unpaid damage" in [e["reason"] for e in events]


def test_suspension_needs_a_reason_and_a_senior_role(owner, receptionist, gym):
    member = register(receptionist, gym)

    assert set_status(receptionist, gym, member, "suspended", "x").status_code == 403
    assert set_status(owner, gym, member, "suspended").json()["error"]["code"] == "reason_required"
    assert set_status(owner, gym, member, "suspended", "Conduct").status_code == 200
    # Nor can the front desk lift it.
    assert set_status(receptionist, gym, member, "active").status_code == 403


def test_receptionist_can_deactivate_but_not_archive(receptionist, gym):
    member = register(receptionist, gym)

    assert set_status(receptionist, gym, member, "inactive").status_code == 200
    assert set_status(receptionist, gym, member, "archived").status_code == 403


# --- search ------------------------------------------------------------------------------


def test_search_filter_and_sort(owner, gym):
    register(owner, gym, name="Asha Rao", phone="+919876543210", email="asha@example.com")
    register(owner, gym, name="Bela Shah", phone="+919000011111", branch=gym.south)
    register(owner, gym, name="Chetan 100%", phone="+919000022222", status="prospect")

    assert listing(owner, gym) == ["Asha Rao", "Bela Shah", "Chetan 100%"]
    assert listing(owner, gym, q="bel") == ["Bela Shah"]
    assert listing(owner, gym, q="M000002") == ["Bela Shah"]
    assert listing(owner, gym, q="98765 432") == ["Asha Rao"]
    assert listing(owner, gym, q="ASHA@") == ["Asha Rao"]
    assert listing(owner, gym, q="100%") == ["Chetan 100%"]
    assert listing(owner, gym, q="%") == ["Chetan 100%"]  # not a wildcard
    assert listing(owner, gym, q="09000 0") == ["Bela Shah", "Chetan 100%"]
    assert listing(owner, gym, q="00000000") == []  # not "match everything"
    assert listing(owner, gym, status="prospect") == ["Chetan 100%"]
    assert listing(owner, gym, branch_id=str(gym.south.id)) == ["Bela Shah"]
    assert listing(owner, gym, sort="number", order="desc")[0] == "Chetan 100%"
    assert owner.get(f"{gym.url}/members", params={"sort": "phone"}).status_code == 422


def test_pagination_holds_with_many_members(owner, db, gym):
    db.execute(
        insert(Member),
        [
            {
                "tenant_id": gym.tenant.id,
                "home_branch_id": gym.north.id,
                "member_number": n,
                "full_name": f"Member {n:05d}",
                "phone": f"+9170{n:08d}",
                "status": "active",
                "joined_on": dt.date(2027, 1, 1),
            }
            for n in range(1, 5001)
        ],
    )
    db.commit()

    first = owner.get(f"{gym.url}/members", params={"page_size": 100}).json()
    last = owner.get(f"{gym.url}/members", params={"page_size": 100, "page": 50}).json()

    assert first["meta"]["total"] == 5000
    assert first["data"][0]["full_name"] == "Member 00001"
    assert last["data"][-1]["full_name"] == "Member 05000"
    assert listing(owner, gym, q="M004321") == ["Member 04321"]
    assert register(owner, gym)["code"] == "M005001"
    assert owner.get(f"{gym.url}/members", params={"page_size": 101}).status_code == 422


# --- boundaries --------------------------------------------------------------------------


@pytest.mark.parametrize("who", ["trainer", "member"])
def test_trainers_and_members_have_no_access_to_member_records(sign_in, gym, who):
    client = sign_in(gym.email(who))

    assert client.get(f"{gym.url}/members").status_code == 403
    assert client.post(f"{gym.url}/members", json=person(gym)).status_code == 403


def test_branch_staff_see_and_change_only_their_branch(owner, receptionist, gym):
    mine = register(receptionist, gym)
    theirs = register(owner, gym, name="South Person", phone="+919000000003", branch=gym.south)
    url = f"{gym.url}/members/{theirs['id']}"

    assert listing(receptionist, gym) == ["Asha Rao"]
    assert listing(receptionist, gym, branch_id=str(gym.south.id)) == []
    assert receptionist.get(url).status_code == 404
    assert receptionist.patch(url, json={"city": "X"}).status_code == 404
    assert receptionist.get(f"{url}/history").status_code == 404
    assert set_status(receptionist, gym, theirs, "inactive").status_code == 404
    south = receptionist.post(
        f"{gym.url}/members", json=person(gym, phone="+919000000004", branch=gym.south)
    )
    assert south.status_code == 404
    moved = receptionist.patch(
        f"{gym.url}/members/{mine['id']}", json={"home_branch_id": str(gym.south.id)}
    )
    assert moved.status_code == 404


def test_another_gyms_member_is_invisible(owner, sign_in, gym, other_gym):
    theirs = register(sign_in(other_gym.email("owner")), other_gym)
    url = f"{gym.url}/members/{theirs['id']}"

    assert owner.get(url).status_code == 404
    assert owner.patch(url, json={"city": "X"}).status_code == 404
    assert owner.get(f"{url}/history").status_code == 404
    assert listing(owner, gym) == []


# --- photo and documents -----------------------------------------------------------------


def document_type(db, gym, **values) -> str:
    kind = LookupValue(
        tenant_id=gym.tenant.id,
        category="document_type",
        code=values.pop("code", "identity"),
        label="Identity",
        **values,
    )
    db.add(kind)
    db.commit()
    return str(kind.id)


def test_photo_is_checked_by_content(receptionist, gym):
    url = f"{gym.url}/members/{register(receptionist, gym)['id']}/photo"

    assert receptionist.put(url, content=PDF).json()["error"]["code"] == "unsupported_image"
    big = receptionist.put(url, content=PNG + b"0" * (1024 * 1024))
    assert big.json()["error"]["code"] == "image_too_large"
    assert receptionist.put(url, content=PNG).status_code == 204
    served = receptionist.get(url)
    assert served.content == PNG and served.headers["x-content-type-options"] == "nosniff"
    assert receptionist.delete(url).status_code == 204
    assert receptionist.get(url).status_code == 404


def test_documents_are_downloads_and_only_seniors_delete_them(owner, receptionist, db, gym):
    member = register(receptionist, gym)
    url = f"{gym.url}/members/{member['id']}/documents"
    params = {"document_type_id": document_type(db, gym), "name": "Aadhaar ün.pdf"}

    html = receptionist.post(url, params=params, content=b"<html><script>")
    assert html.json()["error"]["code"] == "unsupported_document"
    created = receptionist.post(url, params=params, content=PDF).json()["data"]
    assert (created["content_type"], created["size_bytes"]) == ("application/pdf", len(PDF))

    download = receptionist.get(f"{url}/{created['id']}")
    assert download.content == PDF
    assert download.headers["content-disposition"].startswith("attachment;")
    assert receptionist.delete(f"{url}/{created['id']}").status_code == 403
    assert owner.delete(f"{url}/{created['id']}").status_code == 204
    assert owner.get(url).json()["data"] == []


def test_archived_records_are_frozen(owner, db, gym):
    member = register(owner, gym)
    url = f"{gym.url}/members/{member['id']}"
    params = {"document_type_id": document_type(db, gym), "name": "x.pdf"}
    document = owner.post(f"{url}/documents", params=params, content=PDF).json()["data"]
    assert owner.put(f"{url}/photo", content=PNG).status_code == 204
    set_status(owner, gym, member, "inactive")
    set_status(owner, gym, member, "archived")

    for response in (
        owner.put(f"{url}/photo", content=PNG),
        owner.delete(f"{url}/photo"),
        owner.post(f"{url}/documents", params=params, content=PDF),
        owner.delete(f"{url}/documents/{document['id']}"),
    ):
        assert response.json()["error"]["code"] == "member_archived", response.text
    assert owner.get(f"{url}/documents/{document['id']}").content == PDF


def test_document_type_must_be_an_active_one_of_this_gym(owner, db, gym, other_gym):
    member = register(owner, gym)
    url = f"{gym.url}/members/{member['id']}/documents"
    cash = LookupValue(tenant_id=gym.tenant.id, category="payment_method", code="c", label="C")
    db.add(cash)
    db.commit()
    bad = [
        document_type(db, other_gym),
        document_type(db, gym, code="retired", is_active=False),
        str(db.scalars(select(LookupValue.id).where(LookupValue.id == cash.id)).one()),
    ]

    for type_id in bad:
        params = {"document_type_id": type_id, "name": "x.pdf"}
        assert owner.post(url, params=params, content=PDF).status_code == 404
