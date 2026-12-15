"""Member portal: a member record can be tied to the member's sign-in

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("members", sa.Column("membership_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_members_tenant_id_membership_id_tenant_memberships",
        "members",
        "tenant_memberships",
        ["tenant_id", "membership_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        "uq_members_tenant_id_membership_id", "members", ["tenant_id", "membership_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_members_tenant_id_membership_id", "members", type_="unique")
    op.drop_constraint(
        "fk_members_tenant_id_membership_id_tenant_memberships", "members", type_="foreignkey"
    )
    op.drop_column("members", "membership_id")
