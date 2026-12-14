"""Imports every module's models so that Base.metadata is complete (used by Alembic)."""

from app.modules.access.models import RoleAssignment, TenantMembership
from app.modules.configuration.models import (
    Holiday,
    LookupValue,
    OpeningHours,
    OperatingPolicy,
    TenantLogo,
)
from app.modules.identity.models import AccountToken, User, UserSession
from app.modules.members.models import Member, MemberDocument, MemberEvent, MemberPhoto
from app.modules.memberships.models import Freeze, MembershipPlan, Subscription
from app.modules.tenants.models import Branch, Tenant

__all__ = [
    "AccountToken",
    "Branch",
    "Freeze",
    "MembershipPlan",
    "Subscription",
    "Holiday",
    "LookupValue",
    "Member",
    "MemberDocument",
    "MemberEvent",
    "MemberPhoto",
    "OpeningHours",
    "OperatingPolicy",
    "TenantLogo",
    "RoleAssignment",
    "Tenant",
    "TenantMembership",
    "User",
    "UserSession",
]
