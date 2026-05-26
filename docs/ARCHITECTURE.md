# Architecture

## プロセス構成

```
[OpenD GUI 127.0.0.1:11111] ←─TCP─→ [tsunagi-engine] (Pythonデーモン)
                                     ├─ TradingEngine [SIMULATE専用]
                                     │   ├ StateMachine (純関数)
                                     │   ├ OrderRouter (ガード + キュー)
                                     │   └ Reconciler / Ledger
                                     ├─ RealAccountObserver [REAL, 読み取り専用]
                                     ├─ Simulator / Recommender (env非依存)
                                     ├─ FXRateService (moomoo Market.FX → exchangerate.host)
                                     ├─ FastAPI + uvicorn (port 18080)
                                     ├─ pystray (システムトレイ)
                                     └─ SQLite (WAL)
                                                 ↑
                              [Browser × 2] ─── WS / REST
```

## 共通モジュール vs 環境特化

| モジュール | 共通 | デモ特化 | 本番特化 |
|--|:--:|:--:|:--:|
| `engine/state_machine.py` | ✅ | trd_env 受取 | — |
| `engine/order_router.py` | ✅ | place_order 発行 | **物理ガードで発行不能** |
| `engine/reconciler.py` | ✅ | 状態 DB 更新 | — |
| `engine/real_observer.py` | — | — | ✅ 読み取りキャッシュ |
| `simulator/*` | ✅ | — | — |
| `moomoo_client/fx_service.py` | ✅ | — | — |

## 売買ロジック（State Machine）

```
INIT → 初期成行買付 → HOLDING (ref = fill_price)
HOLDING:
  price ≥ ref*(1+TP%) → SELL → WAITING_AFTER_PROFIT
  price ≤ ref*(1-SL%) → SELL → WAITING_AFTER_LOSS
WAITING_AFTER_PROFIT:
  price ≤ ref*(1-DB%) → BUY (再投資全額) → HOLDING
WAITING_AFTER_LOSS:
  price ≤ ref*(1-DB%) → BUY (min(initial_budget, cash)) → HOLDING
```

## 通貨ハンドリング

- **取引: USD**（moomoo は USD で約定、`us_cash` も USD 実値）
- **表示: JPY**（リアルタイム FX で UI 表示時換算）
- **予算入力: JPY**（登録時の FX で USD ロック → `initial_budget_usd` に保存）
- **シミュレーション: USD で計算、JPY 表示時に履歴 FX 換算**

## DB

SQLite (WAL モード). 12 テーブル. CHECK制約:

- `portfolios.role = AUTO_TRADE` は `trd_env = SIMULATE` のみ許可

主要テーブル：
- `portfolios` (本番 / デモ 等)
- `stock_configs` (銘柄ごとの予算・パラメータ・JPY/USD 両通貨)
- `trade_states` (現状態・参照価格・現金ポケット)
- `orders` / `executions` (発注・約定履歴 + FX 記録)
- `price_snapshots` (UI チャート用、1分粒度)
- `fx_rates` (リアルタイム + 履歴 FX キャッシュ)
- `simulation_runs` / `simulation_equity_curve` / `simulation_trades`
- `kline_cache` (履歴 Kline quota 節約)
- `real_positions_cache` / `real_account_snapshot` (本番口座参照)

## 注文発行のレートリミット

- moomoo SDK 制限: `place_order` 15/30s, `modify_order` 20/30s
- `OrderRouter`: スライディングウィンドウ + asyncio.Queue で 14/30s に絞る
- 同一 `stock_config` で `SUBMITTING/SUBMITTED` の orders がある場合 enqueue 拒否（連打防止）

## 価格 tick

`get_market_snapshot` を 1秒ポーリング（購読不要、最大400銘柄/呼び出し）。デモ・本番銘柄を横断して取得し、`StateMachine` (デモのみ) と `WS Hub` (UI 全部) に分配。

## レコメンド・最適化

- ユニバース: S&P500 + NASDAQ100（fallback: 上位 20 銘柄）
- 履歴 Kline quota: 30日内 1銘柄 1quota → max_codes でユーザー制御
- スコア: `return_pct × (1 + win_rate/100)`
- グリッドサーチ: 1300 通り (TP 1-10 × SL 3-15 × DB 1-10) を 1 銘柄 1 quota で実行
