"""Invoice arithmetic. Decimal only; halves round up."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
MAX_AMOUNT = Decimal("9999999999.99")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Totals:
    subtotal: Decimal  # before discounts
    discount_total: Decimal
    tax_amount: Decimal
    total: Decimal


def totals(lines: list[tuple[int, Decimal, Decimal]], tax_rate: Decimal, inclusive: bool) -> Totals:
    """`lines` are (quantity, unit price, discount). Tax is worked out once, on the whole."""
    subtotal = money(sum((quantity * price for quantity, price, _ in lines), ZERO))
    discount = money(sum((off for _, _, off in lines), ZERO))
    net = subtotal - discount
    if inclusive:
        tax = net - money(net * 100 / (100 + tax_rate))
        return Totals(subtotal, discount, tax, net)
    tax = money(net * tax_rate / 100)
    return Totals(subtotal, discount, tax, net + tax)
