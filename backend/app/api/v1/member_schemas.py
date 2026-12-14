"""Bodies for member endpoints."""

import datetime as dt
import uuid
from typing import Annotated

from pydantic import BaseModel, EmailStr, Field, StringConstraints

from app.api.v1.config_schemas import Line, Phone, Short, _Patch
from app.api.v1.schemas import Input, Name, Output
from app.modules.members.models import Gender, MemberStatus

PostalCode = Annotated[str, StringConstraints(max_length=20)]
Relation = Annotated[str, StringConstraints(max_length=50)]
Notes = Annotated[str, StringConstraints(max_length=2000)]


class _ProfileFields(Input):
    email: EmailStr | None = None
    date_of_birth: dt.date | None = None
    gender: Gender | None = None
    address_line1: Line | None = None
    address_line2: Line | None = None
    city: Short | None = None
    state: Short | None = None
    postal_code: PostalCode | None = None
    emergency_contact_name: Name | None = None
    emergency_contact_phone: Phone | None = None
    emergency_contact_relation: Relation | None = None
    notes: Notes | None = None


class RegisterMemberIn(_ProfileFields):
    full_name: Name
    phone: Phone
    home_branch_id: uuid.UUID
    status: Annotated[MemberStatus, Field()] = MemberStatus.ACTIVE
    joined_on: dt.date | None = None
    confirm_possible_duplicate: bool = False


class UpdateMemberIn(_ProfileFields, _Patch):
    _required = ("full_name", "phone", "home_branch_id", "joined_on")

    full_name: Name | None = None
    phone: Phone | None = None
    home_branch_id: uuid.UUID | None = None
    joined_on: dt.date | None = None


class MemberStatusIn(Input):
    status: MemberStatus
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class MemberSummaryOut(Output):
    id: uuid.UUID
    code: str
    full_name: str
    phone: str
    email: str | None
    status: str
    home_branch_id: uuid.UUID
    joined_on: dt.date


class MemberOut(MemberSummaryOut):
    date_of_birth: dt.date | None
    gender: str | None
    address_line1: str | None
    address_line2: str | None
    city: str | None
    state: str | None
    postal_code: str | None
    emergency_contact_name: str | None
    emergency_contact_phone: str | None
    emergency_contact_relation: str | None
    notes: str | None


class MemberEventOut(Output):
    event: str
    occurred_at: dt.datetime
    actor_name: str
    from_status: str | None
    to_status: str | None
    reason: str | None
    detail: str | None
    changed_fields: list[str]


class DocumentOut(BaseModel):
    id: uuid.UUID
    document_type_id: uuid.UUID
    name: str
    content_type: str
    size_bytes: int
    created_at: dt.datetime

    model_config = {"from_attributes": True}
