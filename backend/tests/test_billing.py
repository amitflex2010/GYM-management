"""Invoices, payments, advance, corrections, refunds, reports and boundaries (Sprint 6)."""

import datetime as dt
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.modules.billing.money import totals
from app.modules.configuration.models import LookupValue

TODAY = dt.datetime.now(dt.UTC).date()  # test gyms are on UTC
D = Decimal


def ahead(days: int) -> str:
    return str(TODAY + dt.timedelta(days=days))


# --- arithmetic --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lines", "rate", "inclusive", "expected"),
    [
        ([(1, "100", "0")], "0", True, ("100.00", "0.00", "0.00", "100.00")),
        ([(1, "118", "0")], "18", True, ("118.00", "0.00", "18.00", "118.00")),
        ([(1, "100", "0")], "18", False, ("100.00", "0.00", "18.00", "118.00")),
        ([(3, "33.33", "0.99")], "5", False, ("99.99", "0.99", "4.95", "103.95")),
        # Halves round up.
        ([(1, "0.10", "0")], "5", False, ("0.10", "0.00", "0.01", "0.11")),
        ([(1, "100", "0")], "18", True, ("100.00", "0.00", "15.25", "100.00")),
    ],
)
def test_invoice_totals(lines, rate, inclusive, expected):
    result = totals([(q, D(p), D(off)) for q, p, off in lines], D(rate), inclusive)

    assert (result.subtotal, result.discount_total, result.tax_amount, result.total) == tuple(
        map(D, expected)
    )


# --- helpers -----------------------------------------------------------------------------


class Desk:
    """One gym with a plan and payment methods, driven through the API."""

    def __init__(self, sign_in, db, gym):
        self.gym = gym
        self.owner = sign_in(gym.email("owner"))
        self.desk = sign_in(gym.email("receptionist"))
        methods = [
            LookupValue(
                tenant_id=gym.tenant.id, category="payment_method", code=code, label=code.title()
            )
            for code in ("cash", "upi")
        ]
        db.add_all(methods)
        db.commit()
        self.cash, self.upi = (str(m.id) for m in methods)
        body = {"name": "Monthly", "duration_value": 30, "duration_unit": "days", "price": "100"}
        self.plan = self.owner.post(f"{gym.url}/membership-plans", json=body).json()["data"]["id"]

    def member(self, phone="+919000000001", branch=None) -> str:
        body = {
            "full_name": f"Member {phone[-3:]}",
            "phone": phone,
            "home_branch_id": str((branch or self.gym.north).id),
        }
        response = self.owner.post(f"{self.gym.url}/members", json=body)
        return f"{self.gym.url}/members/{response.json()['data']['id']}"

    def sell(self, member, client=None, **values) -> dict:
        body = {"plan_id": self.plan, **values}
        response = (client or self.owner).post(f"{member}/subscriptions", json=body)
        assert response.status_code == 201, response.text
        return response.json()["data"]

    def account(self, member) -> dict:
        response = self.owner.get(f"{member}/billing")
        assert response.status_code == 200, response.text
        return response.json()["data"]

    def pay(self, member, amount, client=None, **values):
        body = {"amount": str(amount), "method_id": self.cash, **values}
        return (client or self.desk).post(f"{member}/payments", json=body)

    def balance(self, member) -> tuple[str, str]:
        account = self.account(member)
        return account["outstanding"], account["credit"]


@pytest.fixture
def desk(sign_in, db, gym):
    return Desk(sign_in, db, gym)


def code(response) -> str:
    return response.json()["error"]["code"]


# --- invoices and payments ---------------------------------------------------------------


def test_every_sale_raises_an_invoice(desk):
    member = desk.member()

    desk.sell(member, desk.desk)
    desk.sell(member, price="80")

    newest, first = desk.account(member)["invoices"]
    assert (first["code"], first["total"], first["status"]) == ("INV-000001", "100.00", "due")
    assert (newest["subtotal"], newest["discount_total"], newest["total"]) == (
        "100.00",
        "20.00",
        "80.00",
    )
    assert "Monthly" in first["lines"][0]["description"]
    assert desk.balance(member) == ("180.00", "0.00")


def test_tax_settings_apply_to_new_invoices_only(desk):
    member = desk.member()
    desk.sell(member)
    url = f"{desk.gym.url}/billing/settings"
    settings = {"tax_label": "GST", "tax_rate": "18", "prices_include_tax": False}

    assert desk.desk.put(url, json=settings).status_code == 403
    assert desk.owner.put(url, json=settings).status_code == 200
    desk.sell(member)

    newest, first = desk.account(member)["invoices"]
    assert (newest["tax_amount"], newest["total"], newest["tax_label"]) == (
        "18.00",
        "118.00",
        "GST",
    )
    assert (first["tax_amount"], first["total"]) == ("0.00", "100.00")


def test_partial_then_full_payment(desk):
    member = desk.member()
    desk.sell(member)

    assert desk.pay(member, 40).status_code == 201
    invoice = desk.account(member)["invoices"][0]
    assert (invoice["status"], invoice["paid"], invoice["due"]) == (
        "partially_paid",
        "40.00",
        "60.00",
    )
    desk.pay(member, 60)
    assert desk.account(member)["invoices"][0]["status"] == "paid"
    assert desk.balance(member) == ("0.00", "0.00")


def test_advance_is_kept_and_used_on_the_next_invoice(desk):
    member = desk.member()

    desk.pay(member, 130)
    assert desk.balance(member) == ("0.00", "130.00")
    desk.sell(member)
    assert desk.balance(member) == ("0.00", "30.00")
    desk.sell(member)

    assert desk.balance(member) == ("70.00", "0.00")
    assert [i["status"] for i in desk.account(member)["invoices"]] == ["partially_paid", "paid"]


def test_a_payment_can_name_the_invoice_to_pay_first(desk):
    member = desk.member()
    desk.sell(member)
    desk.sell(member)
    newest = desk.account(member)["invoices"][0]["id"]

    desk.pay(member, 120, invoice_id=newest)

    assert [(i["status"], i["due"]) for i in desk.account(member)["invoices"]] == [
        ("paid", "0.00"),
        ("partially_paid", "80.00"),
    ]
    assert code(desk.pay(member, 1, invoice_id=newest)) == "nothing_due"
    assert len(desk.account(member)["payments"]) == 1  # the refused one left no trace


def test_duplicate_references_and_resent_requests(desk):
    first, second = desk.member(), desk.member("+919000000002")

    assert desk.pay(first, 10, method_id=desk.upi, reference="TXN-1").status_code == 201
    assert code(desk.pay(second, 10, method_id=desk.upi, reference="txn-1")) == (
        "duplicate_reference"
    )
    # The same reference under another method is a different thing.
    assert desk.pay(second, 10, reference="TXN-1").status_code == 201

    key = str(uuid.uuid4())
    for _ in range(2):
        assert desk.pay(first, 25, request_key=key).status_code == 201
    assert [p["amount"] for p in desk.account(first)["payments"]] == ["25.00", "10.00"]
    assert code(desk.pay(first, 26, request_key=key)) == "request_reused"


@pytest.mark.parametrize(
    "change",
    [
        {"amount": "0"},
        {"amount": "-5"},
        {"amount": "1.005"},
        {"method_id": str(uuid.uuid4())},
        {"received_on": ahead(1)},
    ],
)
def test_invalid_payments_are_refused(desk, change):
    member = desk.member()

    response = desk.desk.post(
        f"{member}/payments", json={"amount": "5", "method_id": desk.cash} | change
    )

    assert response.status_code in (400, 404, 422), response.text
    assert desk.account(member)["payments"] == []


def test_old_payments_and_discounts_need_a_senior_role(desk):
    member = desk.member()

    assert desk.pay(member, 5, received_on=ahead(-7)).status_code == 201
    assert desk.pay(member, 5, received_on=ahead(-8)).status_code == 403
    assert desk.pay(member, 5, desk.owner, received_on=ahead(-8)).status_code == 201

    line = {"description": "Locker", "unit_price": "20", "discount": "5"}
    assert desk.desk.post(f"{member}/invoices", json={"lines": [line]}).status_code == 403
    assert desk.owner.post(f"{member}/invoices", json={"lines": [line]}).status_code == 201
    too_much = {"description": "Locker", "unit_price": "20", "discount": "21"}
    response = desk.owner.post(f"{member}/invoices", json={"lines": [too_much]})
    assert code(response) == "invalid_discount"


# --- corrections and refunds -------------------------------------------------------------


def test_voiding_returns_money_to_credit_or_to_other_debts(desk):
    member = desk.member()
    desk.sell(member)
    desk.pay(member, 100)
    desk.sell(member)
    paid = desk.account(member)["invoices"][-1]["id"]
    url = f"{member}/invoices/{paid}/void"

    assert desk.desk.post(url, json={"reason": "x"}).status_code == 403
    assert desk.owner.post(url, json={"reason": "Raised in error"}).status_code == 200

    second, first = desk.account(member)["invoices"]
    assert (first["status"], first["due"], second["status"]) == ("void", "0.00", "paid")
    assert code(desk.owner.post(url, json={"reason": "x"})) == "invoice_void"


def test_credit_notes_reduce_what_is_owed(desk):
    member = desk.member()
    desk.sell(member)
    desk.pay(member, 70)
    url = f"{member}/invoices/{desk.account(member)['invoices'][0]['id']}"

    assert desk.desk.post(f"{url}/credit", json={"amount": "1", "reason": "x"}).status_code == 403
    desk.owner.post(f"{url}/credit", json={"amount": "50", "reason": "Gym closed"})

    invoice = desk.account(member)["invoices"][0]
    assert (invoice["total"], invoice["credited"], invoice["paid"]) == ("100.00", "50.00", "50.00")
    assert invoice["credit_notes"][0]["code"] == "CN-000001"
    assert desk.balance(member) == ("0.00", "20.00")  # the overpayment comes back as credit
    too_much = desk.owner.post(f"{url}/credit", json={"amount": "50.01", "reason": "x"})
    assert code(too_much) == "amount_too_large"
    assert code(desk.owner.post(f"{url}/void", json={"reason": "x"})) == "has_credit"
    desk.owner.post(f"{url}/credit", json={"amount": "50", "reason": "All of it"})
    assert desk.account(member)["invoices"][0]["status"] == "credited"
    assert desk.balance(member) == ("0.00", "70.00")


def test_refunds_use_credit_first_then_reopen_invoices(desk):
    member = desk.member()
    desk.sell(member)
    desk.pay(member, 130)
    payment = desk.account(member)["payments"][0]["id"]
    url = f"{member}/payments/{payment}/refund"

    def refund(amount, client=desk.owner):
        body = {"amount": str(amount), "method_id": desk.cash, "reason": "Moved"}
        return client.post(url, json=body)

    assert refund(1, desk.desk).status_code == 403
    assert refund(30).status_code == 201  # exactly the unused part
    assert desk.balance(member) == ("0.00", "0.00")
    assert refund(40).status_code == 201
    assert desk.balance(member) == ("40.00", "0.00")
    assert code(refund("60.01")) == "amount_too_large"
    record = desk.account(member)["payments"][0]
    assert (record["amount"], record["refunded"], record["unused"]) == ("130.00", "70.00", "0.00")


def test_cancelling_before_the_start_voids_the_invoice(desk):
    member = desk.member()
    current = desk.sell(member)
    queued = desk.sell(member)
    desk.pay(member, 200)

    for subscription in (queued, current):
        url = f"{member}/subscriptions/{subscription['id']}/cancel"
        assert desk.owner.post(url, json={"reason": "x"}).status_code == 200

    statuses = [i["status"] for i in desk.account(member)["invoices"]]
    assert statuses == ["void", "paid"]  # the one already used stays owed
    assert desk.balance(member) == ("0.00", "100.00")


def test_an_uninvoiced_membership_can_be_billed_once(desk):
    member = desk.member()
    sale = desk.sell(member)
    invoice = desk.account(member)["invoices"][0]["id"]
    url = f"{member}/subscriptions/{sale['id']}/invoice"
    assert code(desk.desk.post(url)) == "already_invoiced"

    desk.owner.post(f"{member}/invoices/{invoice}/void", json={"reason": "Wrong tax"})
    assert desk.desk.post(url).status_code == 201

    assert [i["status"] for i in desk.account(member)["invoices"]] == ["due", "void"]


def test_billing_appears_in_the_member_history(desk):
    member = desk.member()
    desk.sell(member)
    desk.pay(member, 100)

    events = desk.owner.get(f"{member}/history").json()["data"]

    assert {"invoice_issued", "payment_received"} <= {e["event"] for e in events}


# --- reports -----------------------------------------------------------------------------


def test_reports_reconcile_with_the_records(desk):
    north = desk.member()
    south = desk.member("+919000000002", desk.gym.south)
    desk.sell(north)
    desk.sell(south)
    desk.pay(north, 60)
    desk.pay(south, 150, desk.owner, method_id=desk.upi)
    payment = desk.account(south)["payments"][0]["id"]
    desk.owner.post(
        f"{south}/payments/{payment}/refund",
        json={"amount": "10", "method_id": desk.upi, "reason": "x"},
    )
    url = f"{desk.gym.url}/billing"

    summary = desk.owner.get(f"{url}/summary").json()["data"]
    assert summary["by_method"] == [
        {"method": "Cash", "amount": "60.00"},
        {"method": "Upi", "amount": "150.00"},
    ]
    assert {k: v for k, v in summary.items() if k not in ("by_method", "currency")} == {
        "collected": "210.00",
        "refunded": "10.00",
        "net_collected": "200.00",
        "invoiced": "200.00",
        "credited": "0.00",
        "outstanding": "40.00",
    }
    north_only = desk.owner.get(f"{url}/summary", params={"branch_id": str(desk.gym.north.id)})
    assert north_only.json()["data"]["collected"] == "60.00"
    assert desk.owner.get(f"{url}/payments").json()["meta"]["total"] == 2
    due = desk.owner.get(f"{url}/dues").json()
    assert [(d["full_name"], d["due"]) for d in due["data"]] == [("Member 001", "40.00")]
    assert desk.desk.get(f"{url}/summary").status_code == 403
    bad = desk.owner.get(f"{url}/summary", params={"first": ahead(0), "last": ahead(-1)})
    assert code(bad) == "invalid_period"


# --- boundaries --------------------------------------------------------------------------


def test_branches_gyms_and_roles_are_kept_out(desk, sign_in, db, other_gym):
    south = desk.member("+919000000002", desk.gym.south)
    desk.sell(south)
    north = desk.member()

    assert desk.desk.get(f"{south}/billing").status_code == 404
    assert desk.pay(south, 1).status_code == 404
    assert desk.desk.get(f"{desk.gym.url}/billing/dues").json()["data"] == []
    assert sign_in(desk.gym.email("trainer")).get(f"{north}/billing").status_code == 403
    assert sign_in(other_gym.email("owner")).get(f"{south}/billing").status_code == 404
    # An invoice only works under the member it belongs to.
    invoice = desk.account(south)["invoices"][0]["id"]
    response = desk.owner.post(f"{north}/invoices/{invoice}/void", json={"reason": "x"})
    assert response.status_code == 404
    assert code(desk.pay(north, 5, invoice_id=invoice)) == "not_found"
    foreign = db.scalars(
        select(LookupValue.id).where(LookupValue.tenant_id != desk.gym.tenant.id)
    ).first()
    assert desk.pay(north, 5, method_id=str(foreign or uuid.uuid4())).status_code == 404
