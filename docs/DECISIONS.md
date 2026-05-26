# Architecture Decision Records

## ADR-001: 本番口座では `place_order` を呼ばない

**決定**: 本番口座（`trd_env=REAL`）は読み取り専用。State Machine / OrderRouter は SIMULATE ポートフォリオに対してのみ起動する。

**理由**: 個人運用で本番資金リスクをゼロにする。読み取りだけなら Trade Unlock も不要となり運用が単純化する。

**強制方法**: `OrderRouter._submit` および `enqueue` 入口で `assert_simulate(trd_env)` を呼び、`RealEnvBlocked` を発生。`portfolios.role = AUTO_TRADE AND trd_env != SIMULATE` を CHECK 制約で禁止。

**テスト**: `test_order_router_real_guard.py`。

## ADR-002: 単一 Python プロセスで Engine + FastAPI

**決定**: TradingEngine, RealAccountObserver, FastAPI/uvicorn を同一プロセスで動かす。

**理由**: moomoo SDK のコンテキストおよび push handler は同プロセスに来るため、IPC で分離するとプッシュ転送レイヤーが必要になり複雑化する。個人利用の単一マシン運用ではマイクロサービス化のメリットがない。

**トレードオフ**: 並行性は asyncio で確保。CPU-bound な並列処理（グリッドサーチ）は将来 `ProcessPoolExecutor` を検討。

## ADR-003: 通貨は内部 USD・表示 JPY

**決定**: ストレージ・取引ロジックはすべて USD で完結。UI 表示時にリアルタイム FX で JPY 換算。予算入力は JPY、登録時に USD 換算してロック。

**理由**:
- moomoo は USD で約定、`us_cash` も USD 実値で返るため SoT を USD に統一すれば計算ドリフトが排除できる。
- 米国株売却後の現金は USD のまま保持される（自動換金されない）。
- ユーザーは JPY 感覚で予算を決めたいので入力は JPY。

**履歴 FX**: `exchangerate.host` から日次レートを取得しキャッシュ。バックテストは各日付の歴史 FX で USD → JPY 換算。

## ADR-004: SQLite + WAL

**決定**: DB は SQLite（`%LOCALAPPDATA%\TsunagiStock\tsunagi.db`）、WAL モード必須。

**理由**: 単一マシン・単一プロセス・個人利用で書込量も少ない。マイグレーションは Alembic で将来 PostgreSQL 移行可能な書き方を維持。

## ADR-005: 価格取得は snapshot ポーリング

**決定**: `get_market_snapshot` を 1秒ポーリング。`subscribe(QUOTE)` push は使わない。

**理由**: snapshot は購読クォータ消費なし、最大 400 銘柄/呼び出しで 8 銘柄なら 1 呼び出しで取得可能。push の順序保証や欠損対応が不要になり実装簡略化。

## ADR-006: グラフは lightweight-charts

**決定**: 主要グラフは TradingView 製 lightweight-charts。補助 KPI に Recharts。

**理由**: 35KB gzip で軽量、時系列ローソク・ライン・出来高に最適化、明示的 update API で 1秒 tick 更新でも性能が劣化しない。

## ADR-007: 銘柄追加で初期成行買付

**決定**: 銘柄を新規追加した瞬間、その時点の市場価格で予算分を成行買付。fill_price を参照価格として HOLDING 状態スタート。

**理由**: ユーザー要件「予算額の前後で売買」と整合。「待機して下がったら買う」モードはユーザーが上昇相場で買付ゼロのリスクがある。

**例外**: 既保有銘柄を追加した場合、`average_cost` を参照価格として HOLDING 開始（initial buy はスキップ）。

## ADR-008: 損切後の買い戻しは「当初予算」cap

**決定**: WAITING_AFTER_LOSS から DIP_BUY でリエントリーする際、買付株数 = `floor(min(initial_budget_usd, cash_reserved) / current_price)`。WAITING_AFTER_PROFIT では `floor(cash_reserved / current_price)` で全額再投資。

**理由**: 損切連発でポケットが膨らんでもエントリー額は当初予算でキャップしたい（ユーザー要件）。利確サイクルでは複利効果を享受したい。
