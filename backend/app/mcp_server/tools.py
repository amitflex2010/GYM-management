"""The tool catalogue (documented in docs/mcp.md).

Results carry only what the task needs: no addresses, documents, notes, health records or full
phone numbers.
"""

import datetime as dt
import uuid
from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy.orm import Session

from app.api.v1 import billing as billing_api
from app.api.v1 import memberships as memberships_api
from app.api.v1 import portal as portal
from app.core.errors import ForbiddenError, NotFoundError
from app.mcp_server.server import Runner
from app.modules.access.permissions import Permission
from app.modules.agents import service as agents
from app.modules.attendance import service as attendance
from app.modules.billing import service as billing
from app.modules.classes import service as classes
from app.modules.classes.models import BookingStatus, ClassSession
from app.modules.members import service as members
from app.modules.members.models import Member
from app.modules.memberships import rules
from app.modules.memberships import service as memberships
from app.modules.staff import service as staff
from app.modules.tenants import service as tenants

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
ADD = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
REMOVE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)

Search = Annotated[str, Field(min_length=2, max_length=100)]
Limit = Annotated[int, Field(ge=1, le=50)]


def _require(caller: agents.Caller, permission: Permission) -> None:
    if not caller.context.has_anywhere(permission):
        raise ForbiddenError("You do not have permission to do this.")


def _clock(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _branch_names(db: Session, caller: agents.Caller) -> dict[uuid.UUID, str]:
    return {b.id: b.name for b in tenants.list_branches(db, caller.context.tenant.id, None)}


def _member(db: Session, caller: agents.Caller, member_id: uuid.UUID) -> Member:
    _require(caller, Permission.MEMBER_READ)
    scope = caller.context.branch_scope(Permission.MEMBER_READ)
    return members.get_member(db, caller.context.tenant.id, member_id, scope)


def _named(member: Member) -> dict:
    return {
        "member_id": str(member.id),
        "member_code": member.code,
        "name": member.full_name,
        "status": member.status,
    }


def _class(db: Session, caller: agents.Caller, item: ClassSession) -> dict:
    tenant_id = caller.context.tenant.id
    taken, waiting = classes.counts(db, [item.id])[item.id]
    return {
        "session_id": str(item.id),
        "class": classes.get_type(db, tenant_id, item.class_type_id).name,
        "branch": _branch_names(db, caller)[item.branch_id],
        "date": str(item.date),
        "starts": _clock(item.starts_minute),
        "ends": _clock(item.ends_minute),
        "status": item.status,
        "capacity": item.capacity,
        "booked": taken,
        "waiting": waiting,
    }


def _writable(caller: agents.Caller) -> None:
    if not caller.allow_writes:
        raise ForbiddenError("This access token is read-only.", code="read_only_token")


def _actor(caller: agents.Caller) -> members.Actor:
    return members.Actor(caller.context.user.id, caller.context.membership.full_name)


def register(server: MCPServer, run: Runner) -> None:
    @server.tool(annotations=READ)
    def get_my_access(ctx: Context) -> dict:
        """The gym, today's date there, your roles and branches, and whether changes are
        allowed. Call this first: other tools need the branch ids."""

        def work(db, caller):
            context = caller.context
            scope = (
                None
                if any(g.branch_id is None for g in context.grants)
                else {g.branch_id for g in context.grants}
            )
            return {
                "gym": context.tenant.name,
                "today": str(members.today(context.tenant)),
                "name": context.membership.full_name,
                "roles": sorted({g.role.value for g in context.grants}),
                "changes_allowed": caller.allow_writes,
                "branches": [
                    {"branch_id": str(b.id), "name": b.name, "status": b.status}
                    for b in tenants.list_branches(db, context.tenant.id, scope)
                ],
            }

        return run(ctx, "get_my_access", {}, work)

    @server.tool(annotations=READ)
    def find_members(ctx: Context, query: Search) -> dict:
        """Look members up by name, phone number or member number."""

        def work(db, caller):
            _require(caller, Permission.MEMBER_READ)
            context = caller.context
            scope = context.branch_scope(Permission.MEMBER_READ)
            names = _branch_names(db, caller)
            return {
                "members": [
                    _named(m) | {"home_branch": names[m.home_branch_id], "phone_ends": m.phone[-4:]}
                    for m in attendance.find_members(db, context.tenant, scope, query)
                ]
            }

        return run(ctx, "find_members", {}, work)  # the search text is not audited

    @server.tool(annotations=READ)
    def get_membership_status(ctx: Context, member_id: uuid.UUID) -> dict:
        """A member's memberships, and whether they may train at their home branch now."""

        def work(db, caller):
            member = _member(db, caller, member_id)
            tenant = caller.context.tenant
            branch = tenants.get_branch(db, tenant.id, member.home_branch_id)
            check = attendance.eligibility(db, tenant, member, branch)
            today = members.today(tenant)
            return _named(member) | {
                "home_branch": branch.name,
                "may_train_now": check.allowed,
                "reason": check.reason,
                "memberships": [
                    {
                        "plan": s.plan_name,
                        "starts": str(s.start_date),
                        "ends": str(s.end_date),
                        "status": rules.status_on(s, today),
                    }
                    for s in memberships.list_subscriptions(db, member)
                ],
            }

        return run(ctx, "get_membership_status", {"member_id": str(member_id)}, work)

    @server.tool(annotations=READ)
    def get_attendance_summary(
        ctx: Context, branch_id: uuid.UUID | None = None, date: dt.date | None = None
    ) -> dict:
        """Visit counts for one day (default today) and the six days before it."""

        def work(db, caller):
            _require(caller, Permission.ATTENDANCE_READ)
            context = caller.context
            if branch_id:
                if not context.has(Permission.ATTENDANCE_READ, branch_id):
                    raise NotFoundError("Branch not found.")
                tenants.get_branch(db, context.tenant.id, branch_id)
            day = date or members.today(context.tenant)
            scope = context.branch_scope(Permission.ATTENDANCE_READ)
            result = attendance.summary(db, context.tenant, scope, day, branch_id)
            result["date"] = str(result["date"])
            for row in result["last_7_days"]:
                row["date"] = str(row["date"])
            return result

        args = {"branch_id": branch_id and str(branch_id), "date": date and str(date)}
        return run(ctx, "get_attendance_summary", args, work)

    @server.tool(annotations=READ)
    def get_member_visits(ctx: Context, member_id: uuid.UUID, limit: Limit = 10) -> dict:
        """A member's most recent check-ins, newest first."""

        def work(db, caller):
            _require(caller, Permission.ATTENDANCE_READ)
            member = _member(db, caller, member_id)
            rows, total = attendance.history(
                db,
                caller.context.tenant.id,
                caller.context.branch_scope(Permission.ATTENDANCE_READ),
                member_id=member.id,
                page=1,
                page_size=limit,
            )
            names = _branch_names(db, caller)
            return _named(member) | {
                "total_visits": total,
                "visits": [
                    {
                        "date": str(v.visit_date),
                        "branch": names[v.branch_id],
                        "cancelled": v.cancelled_at is not None,
                    }
                    for v in rows
                ],
            }

        return run(ctx, "get_member_visits", {"member_id": str(member_id)}, work)

    @server.tool(annotations=READ)
    def list_classes(
        ctx: Context,
        branch_id: uuid.UUID,
        first_date: dt.date | None = None,
        days: Annotated[int, Field(ge=1, le=31)] = 7,
    ) -> dict:
        """The class timetable of a branch. Trainers see their own classes."""

        def work(db, caller):
            context = caller.context
            every = context.has(Permission.CLASS_READ, branch_id)
            if not every and not context.has(Permission.CLASS_ATTEND_OWN, branch_id):
                raise NotFoundError("Branch not found.")
            branch = tenants.get_branch(db, context.tenant.id, branch_id)
            first = first_date or classes.today_at(context.tenant, branch)
            found = classes.list_sessions(
                db,
                context.tenant.id,
                first=first,
                last=first + dt.timedelta(days=days - 1),
                branch_id=branch_id,
                trainer_id=None if every else context.membership.id,
            )
            return {"classes": [_class(db, caller, item) for item in found]}

        args = {"branch_id": str(branch_id), "first_date": first_date and str(first_date)}
        return run(ctx, "list_classes", args, work)

    @server.tool(annotations=READ)
    def get_class_roster(ctx: Context, session_id: uuid.UUID) -> dict:
        """Who is booked into or waiting for one class."""

        def work(db, caller):
            found = classes.visible_session(
                db, caller.context, session_id, Permission.CLASS_ATTEND_OWN
            )
            return _class(db, caller, found) | {
                "bookings": [
                    {
                        "booking_id": str(b.id),
                        "status": b.status,
                        **_named(db.get_one(Member, b.member_id)),
                    }
                    | {"status": b.status}
                    for b in classes.bookings(db, found)
                ]
            }

        return run(ctx, "get_class_roster", {"session_id": str(session_id)}, work)

    @server.tool(annotations=READ)
    def get_outstanding_dues(
        ctx: Context, branch_id: uuid.UUID | None = None, limit: Limit = 20
    ) -> dict:
        """Members who owe money, largest amount first."""

        def work(db, caller):
            _require(caller, Permission.BILLING_READ)
            context = caller.context
            rows, total, amount = billing.dues(
                db,
                context.tenant,
                context.branch_scope(Permission.BILLING_READ),
                branch_id=branch_id,
                page=1,
                page_size=limit,
            )
            return {
                "currency": context.tenant.currency,
                "members_owing": total,
                "total_due": str(amount),
                "members": [
                    _named(member) | {"due": str(due), "owing_since": str(since)}
                    for member, due, since in rows
                ],
            }

        args = {"branch_id": branch_id and str(branch_id)}
        return run(ctx, "get_outstanding_dues", args, work)

    @server.tool(annotations=READ)
    def get_member_counts(ctx: Context, branch_id: uuid.UUID | None = None) -> dict:
        """How many members the gym has: in total, by status, and per home branch. Archived
        members are not counted. Use this for any "how many members" question."""

        def work(db, caller):
            _require(caller, Permission.MEMBER_READ)
            context = caller.context
            if branch_id:
                if not context.has(Permission.MEMBER_READ, branch_id):
                    raise NotFoundError("Branch not found.")
                tenants.get_branch(db, context.tenant.id, branch_id)
            scope = context.branch_scope(Permission.MEMBER_READ)
            rows = members.count_by_branch(db, context.tenant, scope, branch_id)
            names = _branch_names(db, caller)
            by_status: dict[str, int] = {}
            by_branch: dict[str, dict[str, int]] = {}
            for branch, status, count in rows:
                by_status[status] = by_status.get(status, 0) + count
                by_branch.setdefault(names[branch], {})[status] = count
            return {
                "total": sum(by_status.values()),
                "by_status": by_status,
                "by_branch": by_branch,
            }

        return run(ctx, "get_member_counts", {"branch_id": branch_id and str(branch_id)}, work)

    @server.tool(annotations=READ)
    def list_my_members(ctx: Context) -> dict:
        """The members assigned to you as their trainer."""

        def work(db, caller):
            _require(caller, Permission.ASSIGNED_MEMBERS_READ)
            names = _branch_names(db, caller)
            found = staff.my_members(db, caller.context)
            return {
                "count": len(found),
                "members": [_named(m) | {"home_branch": names[m.home_branch_id]} for m in found],
            }

        return run(ctx, "list_my_members", {}, work)

    # --- a member's own information: the member is the signed-in person, never an argument ---

    def _self(db: Session, caller: agents.Caller) -> Member:
        _require(caller, Permission.PORTAL_SELF)
        return portal._me(db, caller.context)

    @server.tool(annotations=READ)
    def get_my_summary(ctx: Context) -> dict:
        """Your own membership, whether you may train today, what you owe and recent visits."""

        def work(db, caller):
            member = _self(db, caller)
            context = caller.context
            view = memberships_api.membership_view(db, context, member)
            book = billing_api.account_of(db, context, member).data
            today = members.today(context.tenant)
            rows, total = attendance.history(
                db, context.tenant.id, None, member_id=member.id, page=1, page_size=1
            )
            return _named(member) | {
                "may_train_now": view.entitled,
                "reason": view.reason,
                "memberships": [
                    {
                        "plan": s.plan_name,
                        "status": s.status,
                        "starts": str(s.start_date),
                        "ends": str(s.end_date),
                        "days_left": s.days_remaining,
                    }
                    for s in view.subscriptions
                ],
                "currency": book.currency,
                "amount_owed": str(book.outstanding),
                "credit": str(book.credit),
                "total_visits": total,
                "last_visit": str(rows[0].visit_date) if rows else None,
                "today": str(today),
            }

        return run(ctx, "get_my_summary", {}, work)

    @server.tool(annotations=READ)
    def get_my_visits(ctx: Context, limit: Limit = 10) -> dict:
        """Your own most recent check-ins, newest first."""

        def work(db, caller):
            member = _self(db, caller)
            rows, total = attendance.history(
                db, caller.context.tenant.id, None, member_id=member.id, page=1, page_size=limit
            )
            names = _branch_names(db, caller)
            return {
                "total_visits": total,
                "visits": [
                    {"date": str(v.visit_date), "branch": names[v.branch_id]}
                    for v in rows
                    if v.cancelled_at is None
                ],
            }

        return run(ctx, "get_my_visits", {}, work)

    @server.tool(annotations=READ)
    def get_my_bookings(ctx: Context) -> dict:
        """Your upcoming class bookings and waitlist places."""

        def work(db, caller):
            member = _self(db, caller)
            today = members.today(caller.context.tenant)
            rows = portal._upcoming(db, member, today, 20)
            shown = portal._bookings_out(db, caller.context, [(b, s) for b, s in rows])
            return {
                "bookings": [
                    {
                        "booking_id": str(b.id),
                        "class": b.name,
                        "branch": b.branch_name,
                        "date": str(b.date),
                        "starts": b.starts,
                        "status": b.status,
                    }
                    for b in shown
                ]
            }

        return run(ctx, "get_my_bookings", {}, work)

    @server.tool(annotations=READ)
    def list_bookable_classes(
        ctx: Context,
        first_date: dt.date | None = None,
        days: Annotated[int, Field(ge=1, le=14)] = 7,
    ) -> dict:
        """Classes at your home branch, with whether you can book each and why not."""

        def work(db, caller):
            member = _self(db, caller)
            tenant = caller.context.tenant
            branch = tenants.get_branch(db, tenant.id, member.home_branch_id)
            first = first_date or classes.today_at(tenant, branch)
            found = [
                s
                for s in classes.list_sessions(
                    db,
                    tenant.id,
                    first=first,
                    last=first + dt.timedelta(days=days - 1),
                    branch_id=branch.id,
                )
                if s.status == "scheduled"
            ]
            shown = portal._classes_out(db, caller.context, member, found)
            return {
                "classes": [
                    {
                        "session_id": str(c.id),
                        "class": c.name,
                        "date": str(c.date),
                        "starts": c.starts,
                        "ends": c.ends,
                        "trainer": c.trainer_name,
                        "places_left": max(c.capacity - c.booked, 0),
                        "full": c.full,
                        "already_booked": c.mine is not None,
                        "cannot_book_because": c.problem,
                    }
                    for c in shown
                ]
            }

        return run(
            ctx, "list_bookable_classes", {"first_date": first_date and str(first_date)}, work
        )

    @server.tool(annotations=ADD)
    def book_my_class(
        ctx: Context, session_id: uuid.UUID, confirmation_code: str | None = None
    ) -> dict:
        """Book yourself into a class, or onto its waitlist when full. First call without a
        confirmation_code to get a summary; call again with the code once you agree."""
        args = {"session_id": str(session_id)}

        def work(db, caller):
            member = _self(db, caller)
            context = caller.context
            found = classes.get_session_(db, context.tenant.id, session_id)
            what = _class(db, caller, found)
            if confirmation_code:
                agents.confirm(db, caller, confirmation_code, "book_my_class", args)
            booking = classes.book(
                db,
                context.tenant.id,
                session_id,
                member.id,
                members.Actor(context.user.id, member.full_name),
                preview=not confirmation_code,
            )
            if confirmation_code:
                return {"status": "done", "booking_id": str(booking.id), "result": booking.status}
            place = "onto the waitlist of" if booking.status == BookingStatus.WAITLISTED else "into"
            return {
                "status": "confirmation_required",
                "summary": (
                    f"Book you {place} {what['class']} at {what['branch']} on {what['date']} "
                    f"at {what['starts']}."
                ),
                "confirmation_code": agents.propose(db, caller, "book_my_class", args),
            }

        return run(ctx, "book_my_class", args, work)

    @server.tool(annotations=REMOVE)
    def cancel_my_booking(
        ctx: Context, booking_id: uuid.UUID, confirmation_code: str | None = None
    ) -> dict:
        """Cancel one of your own bookings or waitlist places. First call without a
        confirmation_code to get a summary; call again with the code once you agree."""
        args = {"booking_id": str(booking_id)}

        def work(db, caller):
            member = _self(db, caller)
            context = caller.context
            booking = classes.get_booking(db, context.tenant.id, booking_id)
            if booking.member_id != member.id:
                raise NotFoundError("Booking not found.")  # someone else's looks like none
            what = _class(
                db, caller, classes.get_session_(db, context.tenant.id, booking.session_id)
            )
            if confirmation_code:
                agents.confirm(db, caller, confirmation_code, "cancel_my_booking", args)
            cancelled = classes.cancel_booking(
                db,
                context.tenant.id,
                booking_id,
                members.Actor(context.user.id, member.full_name),
                "Cancelled by the member through the assistant.",
                preview=not confirmation_code,
            )
            if confirmation_code:
                return {"status": "done", "late": cancelled.late_cancel}
            return {
                "status": "confirmation_required",
                "summary": (
                    f"Cancel your booking for {what['class']} on {what['date']} at "
                    f"{what['starts']}."
                    + (" This counts as a late cancellation." if cancelled.late_cancel else "")
                ),
                "confirmation_code": agents.propose(db, caller, "cancel_my_booking", args),
            }

        return run(ctx, "cancel_my_booking", args, work)

    @server.tool(annotations=ADD)
    def book_class(
        ctx: Context,
        session_id: uuid.UUID,
        member_id: uuid.UUID,
        confirmation_code: str | None = None,
    ) -> dict:
        """Book a member into a class, or onto its waitlist when full. First call without a
        confirmation_code to get a summary; call again with the code once the person agrees."""
        args = {"session_id": str(session_id), "member_id": str(member_id)}

        def work(db, caller):
            _writable(caller)
            context = caller.context
            found = classes.visible_session(db, context, session_id, Permission.CLASS_BOOK)
            member = members.get_member(db, context.tenant.id, member_id, None)
            who, what = _named(member), _class(db, caller, found)
            if confirmation_code:
                agents.confirm(db, caller, confirmation_code, "book_class", args)
            booking = classes.book(
                db,
                context.tenant.id,
                session_id,
                member_id,
                _actor(caller),
                preview=not confirmation_code,
            )
            result = booking.status
            if confirmation_code:
                return {"status": "done", "booking_id": str(booking.id), "result": result}
            place = "onto the waitlist of" if result == BookingStatus.WAITLISTED else "into"
            return {
                "status": "confirmation_required",
                "summary": (
                    f"Book {who['name']} ({who['member_code']}) {place} {what['class']} at "
                    f"{what['branch']} on {what['date']} at {what['starts']}."
                ),
                "confirmation_code": agents.propose(db, caller, "book_class", args),
            }

        return run(ctx, "book_class", args, work)

    @server.tool(annotations=REMOVE)
    def cancel_booking(
        ctx: Context, booking_id: uuid.UUID, confirmation_code: str | None = None
    ) -> dict:
        """Cancel a booking or a waitlist place. First call without a confirmation_code to get
        a summary; call again with the code once the person agrees."""
        args = {"booking_id": str(booking_id)}

        def work(db, caller):
            _writable(caller)
            context = caller.context
            booking = classes.get_booking(db, context.tenant.id, booking_id)
            found = classes.visible_session(db, context, booking.session_id, Permission.CLASS_BOOK)
            who = _named(db.get_one(Member, booking.member_id))
            what = _class(db, caller, found)
            if confirmation_code:
                agents.confirm(db, caller, confirmation_code, "cancel_booking", args)
            cancelled = classes.cancel_booking(
                db,
                context.tenant.id,
                booking_id,
                _actor(caller),
                "Cancelled through an assistant.",
                preview=not confirmation_code,
            )
            late = cancelled.late_cancel
            if confirmation_code:
                return {"status": "done", "late": late}
            return {
                "status": "confirmation_required",
                "summary": (
                    f"Cancel the booking of {who['name']} ({who['member_code']}) for "
                    f"{what['class']} on {what['date']} at {what['starts']}."
                    + (" This counts as a late cancellation." if late else "")
                ),
                "confirmation_code": agents.propose(db, caller, "cancel_booking", args),
            }

        return run(ctx, "cancel_booking", args, work)
