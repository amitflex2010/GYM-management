"""Members, their history, photos and documents

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _moment(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _text(name: str, length: int, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(length), nullable=nullable)


def _member_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", "member_id"],
        ["members.tenant_id", "members.id"],
        name=f"fk_{table}_tenant_id_member_id_members",
        ondelete="RESTRICT",
    )


def _check(name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_members_{name}"))


def upgrade() -> None:
    # Lets other tables reference a lookup value together with its tenant.
    op.create_unique_constraint(
        "uq_lookup_values_tenant_id_id", "lookup_values", ["tenant_id", "id"]
    )
    op.create_table(
        "members",
        _id(),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("home_branch_id", sa.Uuid(), nullable=False),
        sa.Column("member_number", sa.Integer(), nullable=False),
        _text("full_name", 200, False),
        _text("phone", 21, False),
        _text("email", 254),
        _text("status", 20, False),
        sa.Column("joined_on", sa.Date(), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        _text("gender", 20),
        _text("address_line1", 200),
        _text("address_line2", 200),
        _text("city", 100),
        _text("state", 100),
        _text("postal_code", 20),
        _text("emergency_contact_name", 200),
        _text("emergency_contact_phone", 30),
        _text("emergency_contact_relation", 50),
        _text("notes", 2000),
        _moment("created_at"),
        _moment("updated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_members"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_members_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "home_branch_id"],
            ["branches.tenant_id", "branches.id"],
            name="fk_members_tenant_id_home_branch_id_branches",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_members_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id", "member_number", name="uq_members_tenant_id_member_number"
        ),
        sa.UniqueConstraint("tenant_id", "phone", name="uq_members_tenant_id_phone"),
        sa.UniqueConstraint("tenant_id", "email", name="uq_members_tenant_id_email"),
        _check("name_not_blank", "btrim(full_name) <> ''"),
        _check("phone_format", "phone ~ '^\\+?[0-9]{5,20}$'"),
        _check("email_lowercase", "email = lower(email)"),
        _check(
            "status_valid",
            "status IN ('prospect', 'active', 'inactive', 'suspended', 'archived')",
        ),
        _check("gender_valid", "gender IN ('female', 'male', 'other', 'undisclosed')"),
    )
    op.create_index("ix_members_tenant_id_full_name", "members", ["tenant_id", "full_name"])
    op.create_index(
        "ix_members_tenant_id_home_branch_id", "members", ["tenant_id", "home_branch_id"]
    )

    op.create_table(
        "member_events",
        _id(),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        _text("event", 40, False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        _text("actor_name", 200, False),
        _text("from_status", 20),
        _text("to_status", 20),
        _text("reason", 500),
        sa.Column(
            "changed_fields",
            postgresql.ARRAY(sa.String(40)),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_member_events"),
        _member_fk("member_events"),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_member_events_actor_user_id_users",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_member_events_member_id_occurred_at", "member_events", ["member_id", "occurred_at"]
    )

    op.create_table(
        "member_photos",
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        _text("content_type", 30, False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        _moment("updated_at"),
        sa.PrimaryKeyConstraint("member_id", name="pk_member_photos"),
        _member_fk("member_photos"),
    )

    op.create_table(
        "member_documents",
        _id(),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("document_type_id", sa.Uuid(), nullable=False),
        _text("name", 200, False),
        _text("content_type", 30, False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        _moment("created_at"),
        _moment("updated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_member_documents"),
        _member_fk("member_documents"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "document_type_id"],
            ["lookup_values.tenant_id", "lookup_values.id"],
            name="fk_member_documents_tenant_id_document_type_id_lookup_values",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_member_documents_member_id", "member_documents", ["member_id"])


def downgrade() -> None:
    for table in ("member_documents", "member_photos", "member_events", "members"):
        op.drop_table(table)
    op.drop_constraint("uq_lookup_values_tenant_id_id", "lookup_values", type_="unique")
