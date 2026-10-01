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
