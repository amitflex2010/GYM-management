"""Staff profiles, weekly hours, trainer assignments and what a trainer sees (Sprint 8)."""

import uuid

import pytest

from app.modules.configuration.models import LookupValue
from tests.factories import make_member, make_user


def code(response) -> str:
    return response.json()["error"]["code"]


class Office:
    def __init__(self, sign_in, db, gym):
        self.gym, self.db = gym, db
        self.owner = sign_in(gym.email("owner"))
        self.desk = sign_in(gym.email("receptionist"))  # North
        self.sign_in = sign_in
        self.trainer_id = str(gym.members["trainer"].id)  # North
        self.phones = 0

    def add_staff(self, who, role="trainer", branch=None) -> str:
        user = make_user(self.db, self.gym.email(who))
        membership = make_member(self.db, self.gym.tenant, user, role, branch)
        self.db.commit()
        return str(membership.id)

    def member(self, branch=None) -> str:
        self.phones += 1
        body = {
            "full_name": f"Person {self.phones}",
            "phone": f"+91900000{self.phones:04}",
            "home_branch_id": str((branch or self.gym.north).id),
            "status": "active",
        }
        response = self.owner.post(f"{self.gym.url}/members", json=body)
        return response.json()["data"]["id"]

    def assign(self, member, trainer, client=None, **values):
        url = f"{self.gym.url}/members/{member}/trainer"
        return (client or self.owner).put(url, json={"trainer_id": trainer, **values})

    def profile(self, who, client=None, **values):
        return (client or self.owner).put(f"{self.gym.url}/staff/{who}", json=values)

    def shifts(self, who, *periods, client=None):
        body = [
            {"branch_id": str(b.id), "weekday": day, "starts": starts, "ends": ends}
            for b, day, starts, ends in periods
        ]
        return (client or self.owner).put(
            f"{self.gym.url}/staff/{who}/shifts", json={"shifts": body}
        )


@pytest.fixture
def office(sign_in, db, gym):
    return Office(sign_in, db, gym)


def test_staff_details_are_private_to_those_who_manage_them(office, db):
    gym = office.gym
    yoga = LookupValue(
        tenant_id=gym.tenant.id, category="trainer_specialization", code="yoga", label="Yoga"
    )
    db.add(yoga)
    db.commit()

    saved = office.profile(
        office.trainer_id,
        job_title="Coach",
        notes="Paid weekly",
        specialization_ids=[str(yoga.id)],
        skills=["Mobility"],
    )

    assert saved.status_code == 200, saved.text
    listed = office.desk.get(f"{gym.url}/staff", params={"role": "trainer"}).json()["data"]
    (coach,) = listed
    assert (coach["job_title"], coach["specializations"]) == ("Coach", ["Yoga"])
    assert "notes" not in coach and "phone" not in coach
    assert office.desk.get(f"{gym.url}/staff/{office.trainer_id}").status_code == 403
    unknown = office.profile(office.trainer_id, specialization_ids=[str(uuid.uuid4())])
    assert code(unknown) == "unknown_specialization"


def test_a_branch_admin_manages_only_their_branchs_ordinary_staff(office, sign_in, gym):
    admin = sign_in(gym.email("north_admin"))
    southerner = office.add_staff("south-trainer", branch=gym.south)
    owner_id = str(gym.members["owner"].id)

    assert office.profile(office.trainer_id, admin, job_title="Coach").status_code == 200
    assert office.profile(southerner, admin).status_code == 404
    assert office.profile(owner_id, admin).status_code == 403
    assert office.profile(office.trainer_id, office.desk).status_code == 403


def test_shifts_cannot_overlap_and_must_be_where_the_person_works(office, gym):
    admin = str(gym.members["admin"].id)  # works everywhere
    north, south = gym.north, gym.south

    overlap = office.shifts(admin, (north, 0, "09:00", "12:00"), (south, 0, "11:00", "14:00"))
    elsewhere = office.shifts(office.trainer_id, (south, 0, "09:00", "12:00"))
    touching = office.shifts(admin, (north, 0, "09:00", "12:00"), (south, 0, "12:00", "14:00"))

    assert code(overlap) == "shift_overlap"
    assert code(elsewhere) == "no_role_at_branch"
    assert touching.status_code == 200, touching.text
    assert [s["warnings"] for s in touching.json()["data"]["shifts"]] == [[], []]


def test_shifts_outside_opening_hours_and_on_leave_are_flagged(office, gym):
    hours = [
        {"weekday": 0, "opens": "06:00", "closes": "12:00"},
        {"weekday": 0, "opens": "12:00", "closes": "20:00"},
    ]
    assert (
        office.owner.put(f"{gym.url}/opening-hours", json={"intervals": hours}).status_code == 200
    )
    office.shifts(
        office.trainer_id,
        (gym.north, 0, "10:00", "14:00"),
        (gym.north, 1, "10:00", "14:00"),
    )
    office.profile(office.trainer_id, engagement_status="on_leave")

    rota = office.desk.get(f"{gym.url}/branches/{gym.north.id}/schedule").json()["data"]

    assert [s["warnings"] for s in rota] == [["on leave"], ["on leave", "outside opening hours"]]
    assert office.desk.get(f"{gym.url}/branches/{gym.south.id}/schedule").status_code == 404


def test_reassignment_keeps_history(office, gym):
    second = office.add_staff("second-trainer")
    member = office.member()

    assert office.assign(member, office.trainer_id, office.desk).status_code == 200
    assert code(office.assign(member, office.trainer_id)) == "already_assigned"
    view = office.assign(member, second, reason="Prefers mornings").json()["data"]

    assert view["current"]["trainer_id"] == second and view["current_available"]
    (old,) = view["history"]
    assert (old["trainer_id"], old["end_reason"]) == (office.trainer_id, "Prefers mornings")
    ended = office.owner.post(f"{gym.url}/members/{member}/trainer/end", json={"reason": "Left"})
    assert ended.json()["data"]["current"] is None
    assert len(ended.json()["data"]["history"]) == 2
    events = office.owner.get(f"{gym.url}/members/{member}/history").json()["data"]
    assert [e["event"] for e in events].count("trainer_assigned") == 2


def test_only_an_active_trainer_at_the_members_branch_can_be_assigned(office, gym):
    north_member, south_member = office.member(), office.member(gym.south)
    receptionist = str(gym.members["receptionist"].id)

    assert code(office.assign(south_member, office.trainer_id)) == "trainer_unavailable"
    assert code(office.assign(north_member, receptionist)) == "trainer_unavailable"
    office.profile(office.trainer_id, engagement_status="on_leave")
    assert code(office.assign(north_member, office.trainer_id)) == "trainer_unavailable"


def test_ending_an_engagement_clears_shifts_and_members(office, gym):
    member = office.member()
    office.assign(member, office.trainer_id)
    office.shifts(office.trainer_id, (gym.north, 0, "09:00", "12:00"))

    saved = office.profile(office.trainer_id, engagement_status="ended").json()["data"]

    assert (saved["members"], saved["shifts"], bool(saved["ended_on"])) == (0, [], True)
    view = office.owner.get(f"{gym.url}/members/{member}/trainer").json()["data"]
    assert view["current"] is None
    refused = office.shifts(office.trainer_id, (gym.north, 0, "09:00", "12:00"))
    assert code(refused) == "engagement_ended"


def test_a_trainer_sees_only_their_own_members_and_little_about_them(office, gym):
    mine, other = office.member(), office.member()
    office.assign(mine, office.trainer_id)
    trainer = office.sign_in(gym.email("trainer"))

    listed = trainer.get(f"{gym.url}/my/members").json()["data"]
    detail = trainer.get(f"{gym.url}/my/members/{mine}").json()["data"]

    assert [m["id"] for m in listed] == [mine]
    assert detail["may_train"] is False and detail["membership"] == "No current membership."
    assert not {"address_line1", "date_of_birth", "email", "notes"} & set(detail)
    assert trainer.get(f"{gym.url}/my/members/{other}").status_code == 404
    for path in ("/members", f"/members/{mine}", f"/members/{mine}/billing", "/staff"):
        assert trainer.get(f"{gym.url}{path}").status_code == 403, path
    assert office.assign(other, office.trainer_id, trainer).status_code == 403
    assert office.desk.get(f"{gym.url}/my/members").status_code == 403

    office.owner.post(f"{gym.url}/members/{mine}/trainer/end", json={"reason": "x"})
    assert trainer.get(f"{gym.url}/my/members/{mine}").status_code == 404


def test_losing_the_trainer_role_is_flagged_on_the_member(office, gym):
    member = office.member()
    office.assign(member, office.trainer_id)
    roles = {"roles": [{"role": "receptionist", "branch_id": str(gym.north.id)}]}
    url = f"{gym.url}/users/{office.trainer_id}/roles"
    assert office.owner.put(url, json=roles).status_code == 200

    view = office.owner.get(f"{gym.url}/members/{member}/trainer").json()["data"]

    assert view["current"] and view["current_available"] is False


def test_other_gyms_are_kept_out(office, sign_in, gym, other_gym):
    member = office.member()
    theirs = str(other_gym.members["trainer"].id)
    stranger = sign_in(other_gym.email("owner"))

    assert office.assign(member, theirs).status_code == 404
    assert office.profile(theirs).status_code == 404
    assert office.assign(member, office.trainer_id, stranger).status_code == 404
    assert stranger.get(f"{other_gym.url}/staff/{office.trainer_id}").status_code == 404
