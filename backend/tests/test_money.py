from __future__ import annotations

import pytest

from tsunagi.utils.money import (
    format_jpy,
    format_usd,
    jpy_to_usd,
    round_jpy,
    round_usd,
    usd_to_jpy,
)


def test_usd_to_jpy_basic():
    assert usd_to_jpy(100.0, 150.0) == 15000.0


def test_jpy_to_usd_basic():
    assert jpy_to_usd(15000.0, 150.0) == 100.0


def test_jpy_to_usd_zero_rate_raises():
    with pytest.raises(ValueError):
        jpy_to_usd(15000.0, 0.0)


def test_round_usd():
    assert round_usd(1.235, 2) == 1.24


def test_round_jpy_integer():
    assert round_jpy(123.6) == 124


def test_format_usd():
    assert format_usd(1234.567) == "$1,234.57"


def test_format_jpy():
    assert format_jpy(150000.4) == "¥150,000"
