"""Builds gyms and users directly in the database."""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.modules.access.models import MembershipStatus, RoleAssignment, TenantMembership
from app.modules.identity.models import User
from app.modules.identity.security import hash_password
from app.modules.identity.service import now
from app.modules.tenants.models import Branch, Tenant

PASSWORD = "correct horse battery"
_PASSWORD_HASH = hash_password(PASSWORD)


def make_user(session: Session, email: str, **values) -> User:
    user = User(**{"email": email, "full_name": email, "password_hash": _PASSWORD_HASH, **values})
    session.add(user)
    session.flush()
    return user


def make_member(session: Session, tenant: Tenant, user: User, role: str, branch=None):
    membership = TenantMembership(
        tenant_id=tenant.id,
        user=user,
        full_name=user.full_name,
        status=MembershipStatus.ACTIVE,
        accepted_at=now(),
    )
    membership.assignments.append(
        RoleAssignment(tenant_id=tenant.id, role=role, branch_id=branch.id if branch else None)
    )
    session.add(membership)
    session.flush()
    return membership


@dataclass
class Gym:
    tenant: Tenant
    north: Branch
    south: Branch
    members: dict[str, TenantMembership]

    @property
    def url(self) -> str:
        return f"/api/v1/tenants/{self.tenant.id}"

    def email(self, who: str) -> str:
        return f"{who}@{self.tenant.slug}.example.com"


def make_gym(session: Session, slug: str) -> Gym:
    """An active gym with two branches and one person per kind of access."""
    tenant = Tenant(name=slug.title(), slug=slug, status="active")
    session.add(tenant)
    session.flush()
    north = Branch(tenant_id=tenant.id, name="North", code="NORTH")
    south = Branch(tenant_id=tenant.id, name="South", code="SOUTH")
    session.add_all([north, south])
    session.flush()
    gym = Gym(tenant, north, south, {})
    people = [
        ("owner", "gym_owner", None),
        ("admin", "gym_admin", None),
        ("north_admin", "gym_admin", north),
        ("receptionist", "receptionist", north),
        ("trainer", "trainer", north),
        ("member", "member", north),
    ]
    for who, role, branch in people:
        user = make_user(session, gym.email(who))
        gym.members[who] = make_member(session, tenant, user, role, branch)
    return gym
