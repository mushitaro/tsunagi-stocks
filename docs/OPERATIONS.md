# TSUNAGI-STOCK 運用ガイド

## 起動

```powershell
# Backend (Engine + API + Tray)
cd C:\Users\kazuh\tsunagi-stocks
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# Migration（初回のみ自動実行されますが手動で確認したい場合）
alembic upgrade head

# 起動（フォアグラウンド）
python -m tsunagi.main

# Frontend (別シェル、開発時のみHMR)
cd frontend
npm install
npm run dev
```

本番運用：`python -m tsunagi.main` を `pythonw.exe` 経由で起動し、Windowsスタートアップフォルダ（`shell:startup`）にショートカットを配置するとログオン時に自動起動します。

## 初回設定

1. moomoo OpenD GUI をインストール・ログイン（`/install-moomoo-opend` スキル参照）
2. ブラウザで `http://127.0.0.1:18080/settings` を開く
3. 「moomoo 口座を自動検出して登録」セクションで：
   - 「デモ口座を登録」→ デモ口座を自動売買用ポートフォリオに紐づけ
   - 「本番口座を登録」→ 本番口座を参照専用に紐づけ
4. デモ画面で銘柄を追加して取引開始

## 画面構成

新動線：**レコメンド → シミュレーション → デモ → 本番 → 最適化**。本番がメインタブ（既定ルート `/` は `/live` にリダイレクト）。

| URL | 用途 | 自動売買 |
|--|--|--|
| `/live` | **本番自動売買**（メインタブ・既定ルート） | ⚠ 任意（既定 OFF） |
| `/recommend` | 期間内リターン上位の銘柄＋推奨パラメータを提示 | — |
| `/simulation` | シミュレーション（ルール売買 / 固定頻度） | — |
| `/demo` | デモ自動売買（最大4銘柄） | ✅ |
| `/optimize` | 銘柄ごとに最適 TP/SL/DB% をグリッドサーチ | — |
| `/settings` | 口座登録・ポートフォリオ確認 | — |

## 通貨

- **すべて内部 USD で計算**：取引・状態・ledger
- **UI 表示は JPY**：リアルタイム為替で換算（USD/JPY badge 上部表示）
- **予算入力は JPY**：登録時の為替で USD ロック → 以降の自動売買に使用
- **シミュレーションは履歴 FX で換算**：各日付に対応する USD/JPY を `exchangerate.host` から取得しキャッシュ

## 安全措置

- **本番口座への自動発注は物理的に不可能**：`OrderRouter` 内部で `assert trd_env == 'SIMULATE'` のハードガード。テスト `test_order_router_real_guard.py` で検証済み。
- **本番 Trade Unlock 不要**：`place_order` を呼ばないため。
- **OpenD 切断時はデモも停止**：自動売買バッファは作らない（損失拡大防止）。
- **取引監査ログ**：moomoo SDK の `~/.futu_trade_audit.jsonl` + アプリ独自 `app_events` テーブル。

## 停止

- トレイアイコン右クリック → 「停止して終了」
- または `POST http://127.0.0.1:18080/api/system/shutdown`

## トラブルシュート

| 症状 | 対応 |
|--|--|
| `OpenD: 切断` バナー | OpenD GUI が起動・ログイン済みか確認、`127.0.0.1:11111` がリッスンしているか |
| 為替レート取得失敗 | `exchangerate.host` への外部接続を確認、最後にキャッシュした値が表示される |
| 銘柄追加で「FX rate unavailable」 | 為替レート取得待ち、数秒待って再試行 |
| デモ口座が `STOCK_AND_OPTION` でない | OpenD と SDK を最新に更新（`/install-moomoo-opend`） |
| `unlock needed` エラー | 本来本番でしか出ないエラー。OpenD GUI で Trade Unlock を手動実施 |

## 開発時のテスト

```powershell
pytest backend/tests -v
```

主要テスト：
- `test_state_machine.py` — 状態遷移の純関数 13ケース
- `test_order_router_real_guard.py` — REAL環境ハードガード
- `test_rule_based_simulator.py` — シミュレーション合成データ
- `test_money.py` / `test_ledger.py` / `test_fx_service.py`

## ファイル配置

- DB: `%LOCALAPPDATA%\TsunagiStock\tsunagi.db` (WAL モード)
- ログ: `%LOCALAPPDATA%\TsunagiStock\logs\tsunagi.log`
- 監査ログ (SDK): `~/.futu_trade_audit.jsonl`

## 拡張ポイント

- 新しい売買ロジック追加：`backend/tsunagi/engine/state_machine.py` に純関数として書き、`orchestrator.py` で評価。
- 新しい simulator モード：`backend/tsunagi/simulator/` に追加し、`runner.py` の `mode` 分岐に登録、CHECK制約も更新（マイグレーション要）。
- WebUIテーマ：`frontend/tailwind.config.ts` の `theme.extend.colors`。
