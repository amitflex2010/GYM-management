"""Request and response bodies. Unknown fields are rejected, so typos do not pass silently."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    model_validator,
)

from app.modules.access.models import TenantMembership
from app.modules.access.permissions import ROLE_PERMISSIONS, Role
from app.modules.identity.security import PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Slug = Annotated[str, StringConstraints(max_length=63, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
BranchCode = Annotated[str, StringConstraints(max_length=20, pattern=r"^[A-Z0-9][A-Z0-9_-]*$")]
NewPassword = Annotated[
    SecretStr, Field(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)
]
# No minimum here: sign-in must not reveal the password rules of existing accounts.
Password = Annotated[SecretStr, Field(max_length=PASSWORD_MAX_LENGTH)]
Token = Annotated[SecretStr, Field(max_length=200)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginIn(Input):
    email: EmailStr
    password: Password


class ChangePasswordIn(Input):
    current_password: Password
    new_password: NewPassword


class ResetRequestIn(Input):
    email: EmailStr


class ResetConfirmIn(Input):
    token: Token
    new_password: NewPassword


class AcceptInvitationIn(Input):
    token: Token
    password: NewPassword | None = None


class RoleIn(Input):
    role: Role
    branch_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def owner_is_gym_wide(self):
        if self.role == Role.GYM_OWNER and self.branch_id:
            raise ValueError("A gym owner role cannot be limited to a branch.")
        return self


Roles = Annotated[list[RoleIn], Field(min_length=1, max_length=50)]


class InviteUserIn(Input):
    email: EmailStr
    full_name: Name
    roles: Roles


class SetRolesIn(Input):
    roles: Roles


class AccountIn(Input):
    email: EmailStr


class OwnerIn(Input):
    email: EmailStr
    full_name: Name


class CreateTenantIn(Input):
    name: Name
    slug: Slug
    owner: OwnerIn


class CreateBranchIn(Input):
    name: Name
    code: BranchCode


class TenantOut(Output):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    created_at: datetime


class BranchOut(Output):
    id: uuid.UUID
    name: str
    code: str
    status: str


class RoleOut(Output):
    role: str
    branch_id: uuid.UUID | None


class GymUserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    status: str
    roles: list[RoleOut]

    @classmethod
    def of(cls, membership: TenantMembership) -> "GymUserOut":
        return cls(
            id=membership.id,
            email=membership.user.email,
            full_name=membership.full_name,
            status=membership.status,
            roles=[RoleOut.model_validate(a) for a in membership.assignments],
        )


class GymRoleOut(RoleOut):
    permissions: list[str]

    @classmethod
    def of(cls, role: str, branch_id: uuid.UUID | None) -> "GymRoleOut":
        return cls(role=role, branch_id=branch_id, permissions=sorted(ROLE_PERMISSIONS[role]))


class MyGymOut(BaseModel):
    tenant: TenantOut
    roles: list[GymRoleOut]


class MeOut(BaseModel):
    email: str
    full_name: str
    is_platform_admin: bool
    gyms: list[MyGymOut]
