"""Roles and what they allow. Defined in code so changes are reviewed and tested.

Later sprints add the permissions of their own modules here.
"""

from enum import StrEnum


class Role(StrEnum):
    GYM_OWNER = "gym_owner"
    GYM_ADMIN = "gym_admin"
    RECEPTIONIST = "receptionist"
    TRAINER = "trainer"
    MEMBER = "member"


class Permission(StrEnum):
    TENANT_READ = "tenant:read"
    BRANCH_READ = "branch:read"
    BRANCH_MANAGE = "branch:manage"  # create, activate, deactivate
    BRANCH_CONFIGURE = "branch:configure"  # details, hours, holidays, policies of a branch
    TENANT_UPDATE = "tenant:update"  # gym profile and logo
    CONFIG_MANAGE = "config:manage"  # gym-wide hours, holidays, policies, reference data
    USER_READ = "user:read"
    USER_MANAGE = "user:manage"

    MEMBER_READ = "member:read"
    MEMBER_MANAGE = "member:manage"  # register, edit, activate, deactivate, documents
    MEMBER_ADMIN = "member:admin"  # suspend, archive, restore, delete documents

    PLAN_MANAGE = "plan:manage"  # membership plans (gym-wide)
    SUBSCRIPTION_MANAGE = "subscription:manage"  # sell, renew, change plan, freeze
    SUBSCRIPTION_ADMIN = "subscription:admin"  # cancel, suspend, extend, price, backdate

    BILLING_READ = "billing:read"  # invoices, payments, dues
    BILLING_RECORD = "billing:record"  # take payments, raise invoices
    BILLING_ADMIN = "billing:admin"  # void, credit, refund, discount, tax, reports

    ATTENDANCE_READ = "attendance:read"  # visit history and daily counts
    ATTENDANCE_RECORD = "attendance:record"  # check members in and out
    ATTENDANCE_OVERRIDE = "attendance:override"  # admit an ineligible member, fix old visits

    STAFF_READ = "staff:read"  # colleagues, trainers and the weekly rota
    STAFF_MANAGE = "staff:manage"  # staff profiles and working hours
    TRAINER_ASSIGN = "trainer:assign"  # give a member a trainer
    ASSIGNED_MEMBERS_READ = "member:read_assigned"  # a trainer's own members, limited

    CLASS_READ = "class:read"  # timetable, rosters, a member's bookings
    CLASS_MANAGE = "class:manage"  # class types, booking rules, scheduling
    CLASS_BOOK = "class:book"  # book, cancel and mark attendance
    CLASS_ATTEND_OWN = "class:attend_own"  # a trainer's own classes

    WORKOUT_COACH = "workout:coach"  # plans, and the workouts of assigned members
    WORKOUT_MANAGE = "workout:manage"  # any plan, and any member's workouts

    PORTAL_SELF = "portal:self"  # a member's own information, in the member portal


_BASIC = frozenset({Permission.TENANT_READ, Permission.BRANCH_READ})

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.GYM_OWNER: frozenset(Permission),
    Role.GYM_ADMIN: _BASIC
    | {
        Permission.USER_READ,
        Permission.USER_MANAGE,
        Permission.BRANCH_CONFIGURE,
        Permission.CONFIG_MANAGE,
        Permission.MEMBER_READ,
        Permission.MEMBER_MANAGE,
        Permission.MEMBER_ADMIN,
        Permission.PLAN_MANAGE,
        Permission.SUBSCRIPTION_MANAGE,
        Permission.SUBSCRIPTION_ADMIN,
        Permission.BILLING_READ,
        Permission.BILLING_RECORD,
        Permission.BILLING_ADMIN,
        Permission.ATTENDANCE_READ,
        Permission.ATTENDANCE_RECORD,
        Permission.ATTENDANCE_OVERRIDE,
        Permission.STAFF_READ,
        Permission.STAFF_MANAGE,
        Permission.TRAINER_ASSIGN,
        Permission.CLASS_READ,
        Permission.CLASS_MANAGE,
        Permission.CLASS_BOOK,
        Permission.WORKOUT_MANAGE,
    },
    Role.RECEPTIONIST: _BASIC
    | {Permission.MEMBER_READ, Permission.MEMBER_MANAGE, Permission.SUBSCRIPTION_MANAGE}
    | {Permission.BILLING_READ, Permission.BILLING_RECORD}
    | {Permission.ATTENDANCE_READ, Permission.ATTENDANCE_RECORD}
    | {Permission.STAFF_READ, Permission.TRAINER_ASSIGN}
    | {Permission.CLASS_READ, Permission.CLASS_BOOK},
    Role.TRAINER: _BASIC
    | {Permission.ASSIGNED_MEMBERS_READ, Permission.CLASS_ATTEND_OWN}
    | {Permission.WORKOUT_COACH},
    Role.MEMBER: _BASIC | {Permission.PORTAL_SELF},
}

# Only an owner may grant these roles, or change the account of someone holding one.
OWNER_MANAGED_ROLES = frozenset({Role.GYM_OWNER, Role.GYM_ADMIN})
