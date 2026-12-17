from decimal import Decimal
from typing import Final

from django.core.exceptions import ValidationError

# The only place that knows 1 unit is 100 minor units; elsewhere, convert at the edges.
MINOR_UNITS_PER_UNIT: Final[int] = 100

_TWO_PLACES: Final[Decimal] = Decimal('0.01')


def from_decimal(amount: Decimal) -> int:
    if not isinstance(amount, Decimal):
        raise ValidationError('Amount must be a decimal number.')
    if not amount.is_finite():
        raise ValidationError('Amount must be a finite number.')
    scaled = amount * MINOR_UNITS_PER_UNIT
    # Scale first: Decimal('1.230') is exactly 123 minor units despite its third place.
    if scaled != scaled.to_integral_value():
        raise ValidationError('Amount cannot have more than two decimal places.')
    return int(scaled)


def to_decimal(minor_units: int) -> Decimal:
    return (Decimal(minor_units) / MINOR_UNITS_PER_UNIT).quantize(_TWO_PLACES)


def format_minor(minor_units: int) -> str:
    """Minor units as exact two-decimal text, e.g. 110000 -> '1100.00', with no float involved."""
    sign = '-' if minor_units < 0 else ''
    units, cents = divmod(abs(minor_units), MINOR_UNITS_PER_UNIT)
    return f'{sign}{units}.{cents:02d}'


def split_proportionally(amount_minor: int, balances_minor: list[int]) -> list[int]:
    """Split amount_minor across balances in proportion, rounding each share down.

    The rounding leftover goes to the largest balance; on a tie, the earliest index wins.
    Balances must be passed in a stable order (e.g. by primary key) for that tie-break to be
    deterministic. Requires amount_minor > 0, every balance >= 0, and a positive balance total.
    """
    total = sum(balances_minor)
    shares = [amount_minor * balance // total for balance in balances_minor]
    largest = max(range(len(balances_minor)), key=lambda index: balances_minor[index])
    shares[largest] += amount_minor - sum(shares)
    return shares


def split_fee_oldest_first(amount_minor: int, balances_minor: list[int]) -> list[int]:
    """Split a fee across balances so that no goal goes below zero.

    Each goal takes its rounded-down proportional share. The leftover units then fill the goals
    in order, oldest first, each up to its room (balance minus share). The leftover always fits:
    when amount_minor <= total, the total room is at least the leftover. Balances must be
    passed oldest first. Requires 0 < amount_minor <= sum(balances_minor).
    """
    total = sum(balances_minor)
    shares = [amount_minor * balance // total for balance in balances_minor]
    leftover = amount_minor - sum(shares)
    for index, balance in enumerate(balances_minor):
        taken = min(leftover, balance - shares[index])
        shares[index] += taken
        leftover -= taken
    return shares
