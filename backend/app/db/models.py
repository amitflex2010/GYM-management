"""Imports every module's models so that Base.metadata is complete (used by Alembic)."""

from app.modules.access.models import RoleAssignment, TenantMembership
from app.modules.agents.models import AccessToken, PendingAction, ToolCall
from app.modules.assistant.models import Conversation, ConversationMessage
from app.modules.attendance.models import Visit
from app.modules.billing.models import (
    Allocation,
    BillingSettings,
    CreditNote,
    Invoice,
    InvoiceLine,
    Payment,
    Refund,
)
from app.modules.classes.models import Booking, ClassSession, ClassSettings, ClassType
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
from app.modules.mobile.models import AppToken, GateTag
from app.modules.notifications.models import (
    AutomationRun,
    Notification,
    NotificationSettings,
    OptOut,
)
from app.modules.staff.models import Shift, StaffProfile, TrainerAssignment
from app.modules.tenants.models import Branch, Tenant
from app.modules.workouts.models import (
    Exercise,
    Measurement,
    PlanAssignment,
    PlanVersion,
    WorkoutLog,
    WorkoutPlan,
)

__all__ = [
    "AccountToken",
    "Allocation",
    "AppToken",
    "BillingSettings",
    "Branch",
    "CreditNote",
    "GateTag",
    "Invoice",
    "InvoiceLine",
    "Payment",
    "Refund",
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
    "Shift",
    "StaffProfile",
    "TrainerAssignment",
    "Booking",
    "ClassSession",
    "ClassSettings",
    "ClassType",
    "Exercise",
    "Measurement",
    "PlanAssignment",
    "PlanVersion",
    "WorkoutLog",
    "WorkoutPlan",
    "AccessToken",
    "PendingAction",
    "ToolCall",
    "Conversation",
    "ConversationMessage",
    "AutomationRun",
    "Notification",
    "NotificationSettings",
    "OptOut",
    "User",
    "Visit",
    "UserSession",
]
