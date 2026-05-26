"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-04-28

"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "portfolios",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(64), nullable=False, unique=True),
        sa.Column("trd_env", sa.String(16), nullable=False),
        sa.Column("role", sa.String(16), nullable=False, server_default="AUTO_TRADE"),
        sa.Column("acc_id", sa.String(32), nullable=False),
        sa.Column("security_firm", sa.String(32), nullable=True),
        sa.Column("jp_acc_type", sa.String(16), nullable=True),
        sa.Column("max_stocks", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("enabled", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("trd_env", "acc_id", name="uq_portfolio_env_acc"),
        sa.CheckConstraint("trd_env IN ('SIMULATE','REAL')", name="ck_portfolio_env"),
        sa.CheckConstraint("role IN ('AUTO_TRADE','OBSERVE')", name="ck_portfolio_role"),
        sa.CheckConstraint(
            "(role = 'OBSERVE') OR (role = 'AUTO_TRADE' AND trd_env = 'SIMULATE')",
            name="ck_portfolio_role_env",
        ),
    )

    op.create_table(
        "stock_configs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "portfolio_id",
            sa.Integer(),
            sa.ForeignKey("portfolios.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("initial_budget_jpy", sa.Float(), nullable=False),
        sa.Column("initial_budget_usd", sa.Float(), nullable=False),
        sa.Column("fx_rate_at_registration", sa.Float(), nullable=False),
        sa.Column("take_profit_pct", sa.Float(), nullable=False, server_default="5.0"),
        sa.Column("stop_loss_pct", sa.Float(), nullable=False, server_default="7.0"),
        sa.Column("dip_buy_pct", sa.Float(), nullable=False, server_default="5.0"),
        sa.Column("enabled", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("portfolio_id", "code", name="uq_stockconfig_portfolio_code"),
    )
    op.create_index(
        "ix_stockconfig_portfolio_enabled", "stock_configs", ["portfolio_id", "enabled"]
    )

    op.create_table(
        "trade_states",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "stock_config_id",
            sa.Integer(),
            sa.ForeignKey("stock_configs.id", ondelete="CASCADE"),
            unique=True,
            nullable=False,
        ),
        sa.Column("state", sa.String(32), nullable=False, server_default="INIT"),
        sa.Column("reference_price_usd", sa.Float(), nullable=True),
        sa.Column("qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cash_reserved_usd", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("last_event_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("consecutive_errors", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "state IN ('INIT','HOLDING','WAITING_AFTER_PROFIT','WAITING_AFTER_LOSS','DISABLED','ERROR')",
            name="ck_state_enum",
        ),
    )
    op.create_index("ix_trade_states_state", "trade_states", ["state"])

    op.create_table(
        "orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("local_order_id", sa.String(40), nullable=False, unique=True),
        sa.Column("moomoo_order_id", sa.String(40), nullable=True),
        sa.Column(
            "stock_config_id",
            sa.Integer(),
            sa.ForeignKey("stock_configs.id"),
            nullable=False,
        ),
        sa.Column("trd_env", sa.String(16), nullable=False),
        sa.Column("acc_id", sa.String(32), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("order_type", sa.String(8), nullable=False, server_default="MARKET"),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.Column("price_at_decision_usd", sa.Float(), nullable=False),
        sa.Column("fx_rate_at_decision", sa.Float(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="SUBMITTING"),
        sa.Column("trigger_reason", sa.String(24), nullable=False),
        sa.Column("reason_detail", sa.Text(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        sa.Column("filled_at", sa.DateTime(), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("side IN ('BUY','SELL')", name="ck_order_side"),
        sa.CheckConstraint(
            "status IN ('SUBMITTING','SUBMITTED','PARTIAL','FILLED','CANCELLED','FAILED')",
            name="ck_order_status",
        ),
    )
    op.create_index("ix_orders_state", "orders", ["stock_config_id", "status"])
    op.create_index("ix_orders_moomoo", "orders", ["moomoo_order_id"])
    op.create_index("ix_orders_created", "orders", ["created_at"])

    op.create_table(
        "executions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "order_id", sa.Integer(), sa.ForeignKey("orders.id"), nullable=False
        ),
        sa.Column("moomoo_deal_id", sa.String(40), nullable=False, unique=True),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.Column("fill_price_usd", sa.Float(), nullable=False),
        sa.Column("fee_usd", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("fx_rate_at_fill", sa.Float(), nullable=True),
        sa.Column("filled_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_executions_order", "executions", ["order_id"])

    op.create_table(
        "price_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "stock_config_id",
            sa.Integer(),
            sa.ForeignKey("stock_configs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("market_price_usd", sa.Float(), nullable=False),
        sa.Column("position_value_usd", sa.Float(), nullable=False),
        sa.Column("cash_reserved_usd", sa.Float(), nullable=False),
        sa.Column("total_principal_usd", sa.Float(), nullable=False),
        sa.Column("fx_rate_usd_jpy", sa.Float(), nullable=True),
    )
    op.create_index("ix_snapshots_stock_ts", "price_snapshots", ["stock_config_id", "ts"])

    op.create_table(
        "fx_rates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pair", sa.String(16), nullable=False, server_default="USD/JPY"),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("rate", sa.Float(), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("kline_type", sa.String(8), nullable=False, server_default="TICK"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("pair", "ts", "kline_type", name="uq_fx_pair_ts_type"),
    )
    op.create_index("ix_fx_rates_pair_ts", "fx_rates", ["pair", "ts"])

    op.create_table(
        "simulation_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_uuid", sa.String(40), nullable=False, unique=True),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("range_label", sa.String(8), nullable=False),
        sa.Column("range_start", sa.DateTime(), nullable=False),
        sa.Column("range_end", sa.DateTime(), nullable=False),
        sa.Column("params_json", sa.Text(), nullable=False),
        sa.Column("initial_capital_usd", sa.Float(), nullable=False),
        sa.Column("final_capital_usd", sa.Float(), nullable=True),
        sa.Column("final_capital_jpy", sa.Float(), nullable=True),
        sa.Column("total_return_pct", sa.Float(), nullable=True),
        sa.Column("win_rate", sa.Float(), nullable=True),
        sa.Column("trade_count", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "mode IN ('FIXED_FREQ','RULE_BASED','RECOMMEND','PARAM_SEARCH')",
            name="ck_sim_mode",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING','RUNNING','DONE','ERROR')",
            name="ck_sim_status",
        ),
    )

    op.create_table(
        "simulation_equity_curve",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "run_id",
            sa.Integer(),
            sa.ForeignKey("simulation_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("equity_usd", sa.Float(), nullable=False),
        sa.Column("equity_jpy", sa.Float(), nullable=True),
        sa.Column("position_qty", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("fx_rate_usd_jpy", sa.Float(), nullable=True),
    )
    op.create_index("ix_simcurve_run_ts", "simulation_equity_curve", ["run_id", "ts"])

    op.create_table(
        "simulation_trades",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "run_id",
            sa.Integer(),
            sa.ForeignKey("simulation_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("price_usd", sa.Float(), nullable=False),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(24), nullable=False),
        sa.Column("pnl_usd", sa.Float(), nullable=True),
        sa.Column("fx_rate_usd_jpy", sa.Float(), nullable=True),
    )
    op.create_index("ix_simtrade_run_ts", "simulation_trades", ["run_id", "ts"])

    op.create_table(
        "kline_cache",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("ktype", sa.String(8), nullable=False),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("open_px", sa.Float(), nullable=False),
        sa.Column("high_px", sa.Float(), nullable=False),
        sa.Column("low_px", sa.Float(), nullable=False),
        sa.Column("close_px", sa.Float(), nullable=False),
        sa.Column("volume", sa.Float(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("code", "ktype", "ts", name="uq_kline_code_type_ts"),
    )
    op.create_index("ix_kline_code_ts", "kline_cache", ["code", "ts"])

    op.create_table(
        "settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value_json", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )

    op.create_table(
        "app_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "ts",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.current_timestamp(),
        ),
        sa.Column("level", sa.String(8), nullable=False),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("stock_config_id", sa.Integer(), nullable=True),
        sa.Column("payload_json", sa.Text(), nullable=True),
    )
    op.create_index("ix_app_events_ts", "app_events", ["ts"])

    op.create_table(
        "real_positions_cache",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "portfolio_id",
            sa.Integer(),
            sa.ForeignKey("portfolios.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("average_cost_usd", sa.Float(), nullable=True),
        sa.Column("market_val_usd", sa.Float(), nullable=True),
        sa.Column("nominal_price_usd", sa.Float(), nullable=True),
        sa.Column("unrealized_pl_usd", sa.Float(), nullable=True),
        sa.Column("pl_ratio_avg_cost", sa.Float(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("portfolio_id", "code", name="uq_realpos_portfolio_code"),
    )
    op.create_index("ix_realpos_portfolio", "real_positions_cache", ["portfolio_id"])

    op.create_table(
        "real_account_snapshot",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "portfolio_id",
            sa.Integer(),
            sa.ForeignKey("portfolios.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("total_assets_usd", sa.Float(), nullable=True),
        sa.Column("us_cash_usd", sa.Float(), nullable=True),
        sa.Column("frozen_cash_usd", sa.Float(), nullable=True),
        sa.Column("market_val_usd", sa.Float(), nullable=True),
        sa.Column("fx_rate_usd_jpy", sa.Float(), nullable=True),
    )
    op.create_index("ix_realacc_portfolio_ts", "real_account_snapshot", ["portfolio_id", "ts"])


def downgrade() -> None:
    op.drop_index("ix_realacc_portfolio_ts", "real_account_snapshot")
    op.drop_table("real_account_snapshot")
    op.drop_index("ix_realpos_portfolio", "real_positions_cache")
    op.drop_table("real_positions_cache")
    op.drop_index("ix_app_events_ts", "app_events")
    op.drop_table("app_events")
    op.drop_table("settings")
    op.drop_index("ix_kline_code_ts", "kline_cache")
    op.drop_table("kline_cache")
    op.drop_index("ix_simtrade_run_ts", "simulation_trades")
    op.drop_table("simulation_trades")
    op.drop_index("ix_simcurve_run_ts", "simulation_equity_curve")
    op.drop_table("simulation_equity_curve")
    op.drop_table("simulation_runs")
    op.drop_index("ix_fx_rates_pair_ts", "fx_rates")
    op.drop_table("fx_rates")
    op.drop_index("ix_snapshots_stock_ts", "price_snapshots")
    op.drop_table("price_snapshots")
    op.drop_index("ix_executions_order", "executions")
    op.drop_table("executions")
    op.drop_index("ix_orders_created", "orders")
    op.drop_index("ix_orders_moomoo", "orders")
    op.drop_index("ix_orders_state", "orders")
    op.drop_table("orders")
    op.drop_index("ix_trade_states_state", "trade_states")
    op.drop_table("trade_states")
    op.drop_index("ix_stockconfig_portfolio_enabled", "stock_configs")
    op.drop_table("stock_configs")
    op.drop_table("portfolios")
