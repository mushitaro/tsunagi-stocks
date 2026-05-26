from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.utcnow()


def _new_uuid() -> str:
    return str(uuid.uuid4())


class Portfolio(Base):
    __tablename__ = "portfolios"
    __table_args__ = (
        UniqueConstraint("trd_env", "acc_id", name="uq_portfolio_env_acc"),
        CheckConstraint("trd_env IN ('SIMULATE','REAL')", name="ck_portfolio_env"),
        CheckConstraint("role IN ('AUTO_TRADE','OBSERVE')", name="ck_portfolio_role"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    trd_env: Mapped[str] = mapped_column(String(16), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="AUTO_TRADE")
    acc_id: Mapped[str] = mapped_column(String(32), nullable=False)
    security_firm: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    jp_acc_type: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, default="JP_TOKUTEI")
    max_stocks: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    # User-set virtual / display capital in JPY. Demo uses this as the mental
    # budget pool (default ¥1,000,000). Real shows it for benchmarking.
    virtual_capital_jpy: Mapped[float] = mapped_column(Float, nullable=False, default=1_000_000.0)
    # Auto-trade master switch per portfolio.
    # SIMULATE defaults to 1 (state machine ON). REAL defaults to 0 — manual orders only.
    auto_trade_enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_now, onupdate=_now
    )

    stock_configs: Mapped[list["StockConfig"]] = relationship(
        back_populates="portfolio", cascade="all, delete-orphan"
    )


class StockConfig(Base):
    __tablename__ = "stock_configs"
    __table_args__ = (
        UniqueConstraint("portfolio_id", "code", name="uq_stockconfig_portfolio_code"),
        Index("ix_stockconfig_portfolio_enabled", "portfolio_id", "enabled"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(
        ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)  # e.g. "US.AAPL"
    initial_budget_jpy: Mapped[float] = mapped_column(Float, nullable=False)
    initial_budget_usd: Mapped[float] = mapped_column(Float, nullable=False)
    fx_rate_at_registration: Mapped[float] = mapped_column(Float, nullable=False)
    take_profit_pct: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    stop_loss_pct: Mapped[float] = mapped_column(Float, nullable=False, default=7.0)
    dip_buy_pct: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_now, onupdate=_now
    )

    portfolio: Mapped["Portfolio"] = relationship(back_populates="stock_configs")
    trade_state: Mapped[Optional["TradeState"]] = relationship(
        back_populates="stock_config", uselist=False, cascade="all, delete-orphan"
    )


class TradeState(Base):
    __tablename__ = "trade_states"
    __table_args__ = (
        CheckConstraint(
            "state IN ('INIT','HOLDING','WAITING_AFTER_PROFIT','WAITING_AFTER_LOSS','DISABLED','ERROR')",
            name="ck_state_enum",
        ),
        # Invariant: a HOLDING row must own at least some shares. (B10)
        CheckConstraint(
            "state != 'HOLDING' OR qty > 0",
            name="ck_trade_state_holding_has_qty",
        ),
        Index("ix_trade_states_state", "state"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    stock_config_id: Mapped[int] = mapped_column(
        ForeignKey("stock_configs.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="INIT")
    reference_price_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # Float to support fractional shares (moomoo Japan + minor US fractional).
    qty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    cash_reserved_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    last_event_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    consecutive_errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_now, onupdate=_now
    )

    stock_config: Mapped["StockConfig"] = relationship(back_populates="trade_state")


class OrderRecord(Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_state", "stock_config_id", "status"),
        Index("ix_orders_moomoo", "moomoo_order_id"),
        Index("ix_orders_created", "created_at"),
        CheckConstraint("side IN ('BUY','SELL')", name="ck_order_side"),
        CheckConstraint(
            # STALE = a FAILED order superseded by a successful reconcile.
            # See backend/tsunagi/engine/reconciler.py for the transition.
            "status IN ('SUBMITTING','SUBMITTED','PARTIAL','FILLED','CANCELLED','FAILED','STALE')",
            name="ck_order_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    local_order_id: Mapped[str] = mapped_column(
        String(40), unique=True, nullable=False, default=_new_uuid
    )
    moomoo_order_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    stock_config_id: Mapped[int] = mapped_column(
        ForeignKey("stock_configs.id"), nullable=False
    )
    trd_env: Mapped[str] = mapped_column(String(16), nullable=False)
    acc_id: Mapped[str] = mapped_column(String(32), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    order_type: Mapped[str] = mapped_column(String(8), nullable=False, default="MARKET")
    qty: Mapped[float] = mapped_column(Float, nullable=False)  # supports fractional
    price_at_decision_usd: Mapped[float] = mapped_column(Float, nullable=False)
    fx_rate_at_decision: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="SUBMITTING")
    trigger_reason: Mapped[str] = mapped_column(String(24), nullable=False)
    reason_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    filled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_now, onupdate=_now
    )


class Execution(Base):
    __tablename__ = "executions"
    __table_args__ = (Index("ix_executions_order", "order_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False)
    moomoo_deal_id: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    qty: Mapped[float] = mapped_column(Float, nullable=False)  # supports fractional
    fill_price_usd: Mapped[float] = mapped_column(Float, nullable=False)
    fee_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fx_rate_at_fill: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    filled_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_now)


class PriceSnapshot(Base):
    __tablename__ = "price_snapshots"
    __table_args__ = (Index("ix_snapshots_stock_ts", "stock_config_id", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    stock_config_id: Mapped[int] = mapped_column(
        ForeignKey("stock_configs.id", ondelete="CASCADE"), nullable=False
    )
    ts: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    market_price_usd: Mapped[float] = mapped_column(Float, nullable=False)
    position_value_usd: Mapped[float] = mapped_column(Float, nullable=False)
    cash_reserved_usd: Mapped[float] = mapped_column(Float, nullable=False)
    total_principal_usd: Mapped[float] = mapped_column(Float, nullable=False)
    fx_rate_usd_jpy: Mapped[Optional[float]] = mapped_column(Float, nullable=True)


class FxRate(Base):
    __tablename__ = "fx_rates"
    __table_args__ = (
        Index("ix_fx_rates_pair_ts", "pair", "ts"),
        UniqueConstraint("pair", "ts", "kline_type", name="uq_fx_pair_ts_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pair: Mapped[str] = mapped_column(String(16), nullable=False, default="USD/JPY")
    ts: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    rate: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    kline_type: Mapped[str] = mapped_column(String(8), nullable=False, default="TICK")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_now)


class SimulationRun(Base):
    __tablename__ = "simulation_runs"
    __table_args__ = (
        CheckConstraint(
            "mode IN ('FIXED_FREQ','RULE_BASED','RECOMMEND','PARAM_SEARCH')",
            name="ck_sim_mode",
        ),
        CheckConstraint(
            "status IN ('PENDING','RUNNING','DONE','ERROR')", name="ck_sim_status"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_uuid: Mapped[str] = mapped_column(
        String(40), unique=True, nullable=False, default=_new_uuid
    )
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    range_label: Mapped[str] = mapped_column(String(8), nullable=False)
    range_start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    range_end: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    params_json: Mapped[str] = mapped_column(Text, nullable=False)
    initial_capital_usd: Mapped[float] = mapped_column(Float, nullable=False)
    final_capital_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    final_capital_jpy: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_return_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    win_rate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    trade_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_now)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class SimulationEquityCurve(Base):
    __tablename__ = "simulation_equity_curve"
    __table_args__ = (Index("ix_simcurve_run_ts", "run_id", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("simulation_runs.id", ondelete="CASCADE"), nullable=False
    )
    ts: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    equity_usd: Mapped[float] = mapped_column(Float, nullable=False)
    equity_jpy: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # Fractional — moomoo Japan supports sub-share qty (e.g. 0.3109)
    position_qty: Mapped[float] = mapped_column(Float, nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    fx_rate_usd_jpy: Mapped[Optional[float]] = mapped_column(Float, nullable=True)


class SimulationTrade(Base):
    __tablename__ = "simulation_trades"
    __table_args__ = (Index("ix_simtrade_run_ts", "run_id", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("simulation_runs.id", ondelete="CASCADE"), nullable=False
    )
    ts: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    price_usd: Mapped[float] = mapped_column(Float, nullable=False)
    # Fractional — moomoo Japan supports sub-share qty
    qty: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str] = mapped_column(String(24), nullable=False)
    pnl_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fx_rate_usd_jpy: Mapped[Optional[float]] = mapped_column(Float, nullable=True)


class KlineCache(Base):
    __tablename__ = "kline_cache"
    __table_args__ = (
        UniqueConstraint("code", "ktype", "ts", name="uq_kline_code_type_ts"),
        Index("ix_kline_code_ts", "code", "ts"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    ktype: Mapped[str] = mapped_column(String(8), nullable=False)
    ts: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    open_px: Mapped[float] = mapped_column(Float, nullable=False)
    high_px: Mapped[float] = mapped_column(Float, nullable=False)
    low_px: Mapped[float] = mapped_column(Float, nullable=False)
    close_px: Mapped[float] = mapped_column(Float, nullable=False)
    volume: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_now)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value_json: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_now, onupdate=_now
    )


class AppEvent(Base):
    __tablename__ = "app_events"
    __table_args__ = (Index("ix_app_events_ts", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.current_timestamp())
    level: Mapped[str] = mapped_column(String(8), nullable=False)
    category: Mapped[str] = mapped_column(String(16), nullable=False)
    stock_config_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    payload_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class RealPositionCache(Base):
    __tablename__ = "real_positions_cache"
    __table_args__ = (
        UniqueConstraint("portfolio_id", "code", name="uq_realpos_portfolio_code"),
        Index("ix_realpos_portfolio", "portfolio_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(
        ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    # Float (not int) — moomoo Japan supports fractional shares (e.g. 0.3109)
    qty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    average_cost_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    market_val_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    nominal_price_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    unrealized_pl_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pl_ratio_avg_cost: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_now)


class RealAccountSnapshot(Base):
    __tablename__ = "real_account_snapshot"
    __table_args__ = (Index("ix_realacc_portfolio_ts", "portfolio_id", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(
        ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False
    )
    ts: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_now)
    total_assets_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    us_cash_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    frozen_cash_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    market_val_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fx_rate_usd_jpy: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
