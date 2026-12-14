"""Rupee <-> paise helpers.

The database and Razorpay both work in paise (integers). API payloads use
rupees (decimals). Convert at the edges only.
"""

from decimal import Decimal, ROUND_HALF_UP

HUNDRED = Decimal("100")


def to_paise(amount: Decimal | int | float | str) -> int:
    """Convert a rupee amount to whole paise, rounding half up."""
    value = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    return int((value * HUNDRED).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def to_rupees(paise: int | None) -> float | None:
    """Convert paise to a rupee float for JSON responses."""
    if paise is None:
        return None
    return float(Decimal(paise) / HUNDRED)
