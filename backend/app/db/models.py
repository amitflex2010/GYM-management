"""Imports every module's models so that Base.metadata is complete (used by Alembic)."""

from app.modules.access.models import RoleAssignment, TenantMembership
from app.modules.identity.models import AccountToken, User, UserSession
from app.modules.tenants.models import Branch, Tenant

__all__ = [
    "AccountToken",
    "Branch",
    "RoleAssignment",
    "Tenant",
    "TenantMembership",
    "User",
    "UserSession",
]
