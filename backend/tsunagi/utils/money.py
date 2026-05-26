from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal


def usd_to_jpy(usd_amount: float, fx_rate: float) -> float:
    return float(usd_amount) * float(fx_rate)


def jpy_to_usd(jpy_amount: float, fx_rate: float) -> float:
    if fx_rate <= 0:
        raise ValueError("fx_rate must be positive")
    return float(jpy_amount) / float(fx_rate)


def round_usd(amount: float, places: int = 2) -> float:
    return float(Decimal(str(amount)).quantize(Decimal(10) ** -places, rounding=ROUND_HALF_EVEN))


def round_jpy(amount: float) -> int:
    return int(Decimal(str(amount)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def format_usd(amount: float, places: int = 2) -> str:
    return f"${amount:,.{places}f}"


def format_jpy(amount: float | int) -> str:
    return f"¥{int(round(amount)):,}"
