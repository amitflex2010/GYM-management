"""Imports every module's models so that Base.metadata is complete (used by Alembic)."""

from app.modules.tenants.models import Branch, Tenant

__all__ = ["Branch", "Tenant"]
