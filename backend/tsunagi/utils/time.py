from __future__ import annotations

from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UTC = timezone.utc

RTH_OPEN = time(9, 30)
RTH_CLOSE = time(16, 0)


def now_utc() -> datetime:
    return datetime.now(tz=UTC)


def now_et() -> datetime:
    return datetime.now(tz=ET)


def is_us_rth(now: datetime | None = None) -> bool:
    """Best-effort RTH check using local clock + ET timezone.

    Authoritative source is moomoo `get_global_state().market_us`; use this
    function only as a coarse pre-filter or fallback.
    """
    et = (now or now_utc()).astimezone(ET)
    if et.weekday() >= 5:
        return False
    return RTH_OPEN <= et.time() <= RTH_CLOSE
