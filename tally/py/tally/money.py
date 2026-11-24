"""Money. Amounts are always integers in the currency's minor units."""

from __future__ import annotations

from typing import Any

from .errors import bad_request

# ISO 4217 code -> number of minor units (decimal places).
CURRENCIES = {"USD": 2, "EUR": 2, "GBP": 2, "JPY": 0, "KWD": 3}

MAX_AMOUNT = 10**12


def minor_units(currency: str) -> int:
    try:
        return CURRENCIES[currency]
    except KeyError:
        raise bad_request("invalid_currency", f"unsupported currency {currency!r}") from None


def parse_amount(value: Any) -> int:
    """A positive whole number of minor units, at most MAX_AMOUNT."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise bad_request("invalid_amount", "amount must be a whole number of minor units")
    if value <= 0:
        raise bad_request("invalid_amount", "amount must be positive")
    if value > MAX_AMOUNT:
        raise bad_request("invalid_amount", f"amount must be at most {MAX_AMOUNT}")
    return value


def format_amount(amount: int, currency: str) -> str:
    """1234 USD -> '12.34'; 1234 JPY -> '1234'; 1234 KWD -> '1.234'."""
    places = minor_units(currency)
    sign = "-" if amount < 0 else ""
    whole, frac = divmod(abs(amount), 10**places)
    return f"{sign}{whole}" if places == 0 else f"{sign}{whole}.{frac:0{places}d}"


def split_refund(amount: int, parts: int, currency: str) -> list[int]:
    """Returns a list of `parts` amounts, in minor units, whose sum equals `amount`; no part
    differs from another by more than one minor unit; negative or zero `parts` raises `ValueError`.

    Used by staged refunds, where a merchant refunds in instalments.
    """
    if parts <= 0:
        raise ValueError("parts must be positive")
    minor_units(currency)
    base, extra = divmod(amount, parts)
    return [base + 1] * extra + [base] * (parts - extra)
