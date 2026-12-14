import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.modules.tenants.models import Branch, Tenant


def make_tenant(session, slug="iron-house", **values) -> Tenant:
    tenant = Tenant(**{"name": "Iron House", "slug": slug, **values})
    session.add(tenant)
    session.flush()
    return tenant


def assert_rejected(session, record, constraint: str) -> None:
    with pytest.raises(IntegrityError) as caught, session.begin_nested():
        session.add(record)
        session.flush()
    assert caught.value.orig.diag.constraint_name == constraint


def test_defaults_and_relationship(session):
    tenant = make_tenant(session)
    tenant.branches.append(Branch(name="Downtown", code="DT"))
    session.commit()
    session.expire_all()

    stored = session.scalars(select(Tenant)).one()
    assert stored.id is not None
    assert stored.status == "pending"
    assert stored.created_at.tzinfo is not None
    assert [(b.code, b.status) for b in stored.branches] == [("DT", "active")]


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        ({"name": "   "}, "ck_tenants_name_not_blank"),
        ({"slug": "Not A Slug"}, "ck_tenants_slug_format"),
        ({"status": "unknown"}, "ck_tenants_status_valid"),
    ],
)
def test_invalid_tenant_is_rejected(session, values, constraint):
    record = Tenant(**{"name": "Gym", "slug": "gym", **values})
    assert_rejected(session, record, constraint)


def test_tenant_slug_is_unique(session):
    make_tenant(session)
    assert_rejected(session, Tenant(name="Copy", slug="iron-house"), "uq_tenants_slug")


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        ({"name": " "}, "ck_branches_name_not_blank"),
        ({"code": "lower case"}, "ck_branches_code_format"),
        ({"status": "closed"}, "ck_branches_status_valid"),
    ],
)
def test_invalid_branch_is_rejected(session, values, constraint):
    tenant = make_tenant(session)
    record = Branch(**{"tenant_id": tenant.id, "name": "Main", "code": "MAIN", **values})
    assert_rejected(session, record, constraint)


def test_branch_code_is_unique_per_tenant_only(session):
    first = make_tenant(session)
    second = make_tenant(session, slug="other-gym")
    session.add_all(
        [
            Branch(tenant_id=first.id, name="Main", code="MAIN"),
            Branch(tenant_id=second.id, name="Main", code="MAIN"),
        ]
    )
    session.flush()

    duplicate = Branch(tenant_id=first.id, name="Again", code="MAIN")
    assert_rejected(session, duplicate, "uq_branches_tenant_id_code")


def test_branch_requires_an_existing_tenant(session):
    orphan = Branch(tenant_id="00000000-0000-0000-0000-000000000000", name="Orphan", code="ORPHAN")
    assert_rejected(session, orphan, "fk_branches_tenant_id_tenants")


def test_tenant_with_branches_cannot_be_deleted(session):
    tenant = make_tenant(session)
    tenant.branches.append(Branch(name="Main", code="MAIN"))
    session.flush()

    with pytest.raises(IntegrityError) as caught, session.begin_nested():
        session.delete(tenant)
        session.flush()
    assert caught.value.orig.diag.constraint_name == "fk_branches_tenant_id_tenants"
