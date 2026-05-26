"""Auto-detect demo + real accounts and their security_firm.

Mirrors `.agents/skills/moomooapi/scripts/trade/get_accounts.py` logic: iterate
all SecurityFirm values, deduplicate by acc_id, return both demo and real
US-trading-permitted accounts.
"""
from __future__ import annotations

from dataclasses import dataclass

from loguru import logger

from tsunagi.config import get_settings
from tsunagi.moomoo_client.sdk import sdk


@dataclass(frozen=True)
class AccountInfo:
    acc_id: str
    trd_env: str  # 'SIMULATE' / 'REAL'
    acc_type: str
    sim_acc_type: str | None
    security_firm: str | None
    trdmarket_auth: list[str]
    acc_role: str
    jp_acc_type: list[str]


def _format_enum(val: object) -> str:
    return getattr(val, "name", str(val))


def _all_security_firms() -> list:
    sf = sdk.SecurityFirm
    names = [
        "FUTUSECURITIES",
        "FUTUINC",
        "FUTUSG",
        "FUTUAU",
        "FUTUCA",
        "FUTUJP",
        "FUTUMY",
    ]
    return [getattr(sf, n) for n in names if hasattr(sf, n)]


def list_accounts() -> list[AccountInfo]:
    """Return de-duplicated account list across all security firms."""
    out: dict[str, AccountInfo] = {}
    settings = get_settings()
    for firm in _all_security_firms():
        try:
            ctx = sdk.OpenSecTradeContext(
                host=settings.futu_opend_host,
                port=settings.futu_opend_port,
                filter_trdmarket=sdk.TrdMarket.US,
                security_firm=firm,
            )
        except Exception as e:
            logger.debug(f"create ctx for {firm} failed: {e}")
            continue
        try:
            ret, data = ctx.get_acc_list()
            if ret != sdk.RET_OK:
                logger.debug(f"get_acc_list({firm}) error: {data}")
                continue
            if hasattr(data, "iloc"):
                for i in range(len(data)):
                    row = data.iloc[i]
                    acc_id = str(row.get("acc_id"))
                    if acc_id in out:
                        continue
                    auth = row.get("trdmarket_auth", [])
                    auth_list = [_format_enum(x) for x in auth] if hasattr(auth, "__iter__") else []
                    jp_types = row.get("jp_acc_type", [])
                    jp_list = (
                        [_format_enum(x) for x in jp_types]
                        if hasattr(jp_types, "__iter__")
                        else []
                    )
                    out[acc_id] = AccountInfo(
                        acc_id=acc_id,
                        trd_env=_format_enum(row.get("trd_env")),
                        acc_type=_format_enum(row.get("acc_type")),
                        sim_acc_type=_format_enum(row.get("sim_acc_type"))
                        if row.get("sim_acc_type") is not None
                        else None,
                        security_firm=_format_enum(row.get("security_firm")),
                        trdmarket_auth=auth_list,
                        acc_role=_format_enum(row.get("acc_role")),
                        jp_acc_type=jp_list,
                    )
        finally:
            try:
                ctx.close()
            except Exception:
                pass
    return list(out.values())


def filter_us_demo(accounts: list[AccountInfo]) -> list[AccountInfo]:
    return [a for a in accounts if a.trd_env == "SIMULATE" and "US" in a.trdmarket_auth]


def filter_us_real(accounts: list[AccountInfo]) -> list[AccountInfo]:
    return [
        a
        for a in accounts
        if a.trd_env == "REAL"
        and "US" in a.trdmarket_auth
        and a.acc_role.upper() != "MASTER"
    ]
