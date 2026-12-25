"""The values of the measures: exact inside, and only formatted to be shown.

A metric returns a list, a number, a bool, a text or None, or one of the classes below when the
number needs a special format. `display` gives what the label shows and `number` what the
statistics of several models use.
"""
import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Optional

DECIMALS = 2
LARGEST_PLAIN_COUNT = 1_000_000


@dataclass(frozen=True)
class Count:
    """A number that may be huge, infinite, or an estimation: '≤ 1.23e45'."""
    value: int | float
    approximation: Optional[str] = None  # '≈', '≤' or '≥'

    def __str__(self) -> str:
        if self.value == math.inf:
            return '∞ (inf)'
        text = (scientific_notation(self.value) if self.value > LARGEST_PLAIN_COUNT
                else str(self.value))
        return f'{self.approximation} {text}' if self.approximation else text


@dataclass(frozen=True)
class Percentage:
    """A share, from 0 to 1. The tiny ones do not become a zero: '1.23e-45%'."""
    value: int | float

    def __str__(self) -> str:
        percentage = self.value * 100
        rounded = round(percentage, DECIMALS)
        if percentage and not rounded:
            return f'{percentage:.{DECIMALS}e}%'
        return f'{rounded}%'


def display(value: Any) -> Any:
    """What the label shows and its JSON has."""
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    if isinstance(value, (Count, Percentage)):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return '∞' if value > 0 else None  # not valid in JSON
        rounded = round(value, DECIMALS)
        return int(rounded) if rounded.is_integer() else rounded
    if isinstance(value, (list, tuple)):
        return [display(element) for element in value]
    if isinstance(value, str):
        return value.replace('"', '')
    return value


def number(value: Any) -> Optional[int | float]:
    """The number for the statistics, or None if there is no number in the value."""
    if isinstance(value, (Count, Percentage)):
        return value.value
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, (list, tuple)):
        return len(value)
    return None


def scientific_notation(value: int, decimals: int = DECIMALS) -> str:
    """1234567 -> '1.23e6', without the limits of float and of str for huge numbers."""
    digits = ''.join(map(str, Decimal(value).as_tuple().digits))
    return f'{digits[0]}.{digits[1:decimals + 1]}e{len(digits) - 1}'
