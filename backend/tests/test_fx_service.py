"""FX service tests using respx for HTTP mocking."""
from __future__ import annotations

from datetime import date

import httpx
import pytest
import respx

from tsunagi.config import get_settings
from tsunagi.moomoo_client.fx_service import FXRateService


@pytest.mark.asyncio
async def test_external_fallback_returns_rate(monkeypatch):
    s = get_settings()
    base = s.fx_fallback_url
    svc = FXRateService()

    # disable moomoo path
    async def _no_moomoo():
        return None

    monkeypatch.setattr(svc, "_fetch_from_moomoo", _no_moomoo)

    # disable persist (no DB in this test)
    async def _no_persist(quote, *, kline_type):
        return None

    monkeypatch.setattr(svc, "_persist", _no_persist)

    with respx.mock:
        respx.get(f"{base}/latest").mock(
            return_value=httpx.Response(200, json={"rates": {"JPY": 150.25}})
        )
        quote = await svc.get_current_rate()
    assert quote.rate == 150.25
    assert quote.source == "FRANKFURTER"


@pytest.mark.asyncio
async def test_external_failure_uses_cached(monkeypatch):
    s = get_settings()
    base = s.fx_fallback_url
    svc = FXRateService()

    async def _no_moomoo():
        return None

    monkeypatch.setattr(svc, "_fetch_from_moomoo", _no_moomoo)

    async def _no_persist(quote, *, kline_type):
        return None

    monkeypatch.setattr(svc, "_persist", _no_persist)

    from datetime import datetime

    from tsunagi.moomoo_client.fx_service import FxQuote

    async def _stub_cached():
        return FxQuote(rate=148.0, ts=datetime.utcnow(), source="CACHED")

    monkeypatch.setattr(svc, "_load_last_cached", _stub_cached)

    with respx.mock:
        respx.get(f"{base}/latest").mock(return_value=httpx.Response(500))
        quote = await svc.get_current_rate()
    assert quote.rate == 148.0
    assert quote.source == "CACHED"
