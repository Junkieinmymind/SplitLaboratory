"""Exact money parsing and formatting for the public API boundary."""

from __future__ import annotations

import re

_MONEY_RE = re.compile(r"^(0|[1-9][0-9]{0,8})\.([0-9]{2})$")


class MoneyFormatError(ValueError):
    """Money was not supplied as a canonical decimal string."""


class UnsupportedRiskPrecision(ValueError):
    """The legacy Risk Engine currently accepts whole RUB, not fractional RUB."""


def parse_money(value: str) -> int:
    """Parse a canonical decimal RUB string to integer kopecks.

    Floats and JSON numbers are intentionally rejected. This avoids binary
    floating-point arithmetic at the API boundary.
    """
    if not isinstance(value, str):
        raise MoneyFormatError("Money must be a string with exactly two decimals")
    match = _MONEY_RE.fullmatch(value)
    if match is None:
        raise MoneyFormatError("Money must use the format 123.45")
    rubles = int(match.group(1))
    kopecks = int(match.group(2))
    return rubles * 100 + kopecks


def format_money(amount_minor: int) -> str:
    """Format signed kopecks as a canonical decimal RUB string."""
    if type(amount_minor) is not int:
        raise MoneyFormatError("Minor money amount must be an integer")
    sign = "-" if amount_minor < 0 else ""
    rubles, kopecks = divmod(abs(amount_minor), 100)
    return f"{sign}{rubles}.{kopecks:02d}"


def to_whole_rubles(amount_minor: int, *, field_name: str) -> int:
    """Convert kopecks to the current whole-RUB Risk Engine input."""
    if type(amount_minor) is not int or amount_minor < 0:
        raise MoneyFormatError(f"{field_name} must be a non-negative money amount")
    if amount_minor % 100:
        raise UnsupportedRiskPrecision(
            f"{field_name} must be a whole RUB amount until Risk Engine minor-unit "
            "migration is completed"
        )
    return amount_minor // 100
