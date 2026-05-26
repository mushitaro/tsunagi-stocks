# TSUNAGI-STOCK

米国株自動売買アプリ。moomoo Python SDK + OpenD ベース。

## 構成

- `backend/`：Python（FastAPI + SQLAlchemy + moomoo-api）。SQLite 単一ファイル DB。
- `frontend/`：React + TypeScript + Vite。ブラウザを2モニターに配置。
- `.agents/skills/`：moomoo API / OpenD インストール参考スキル（変更しない）。

## 前提

1. **moomoo OpenD GUI** がインストール・ログイン済み（`/install-moomoo-opend` スキル参照）。
2. デフォルトの listen address は `127.0.0.1:11111`。
3. デモ口座（米国・STOCK_AND_OPTION型）で自動売買、本番口座は読み取りのみ。
4. 本番取引のための Trade Unlock は不要（このアプリは本番では `place_order` を呼ばない）。

## セットアップ

```powershell
# Backend
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
alembic upgrade head

# Frontend
cd ../frontend
npm install
```

## 起動

```powershell
# 開発時：バックエンド
python -m tsunagi.main

# 開発時：フロントエンド（HMR）
cd frontend
npm run dev
```

UI（タブ構成 — 本番がメインタブ・既定ルート `/`）:

- 本番自動売買：<http://127.0.0.1:18080/live>
- レコメンド：<http://127.0.0.1:18080/recommend>
- シミュレーション：<http://127.0.0.1:18080/simulation>
- デモ自動売買：<http://127.0.0.1:18080/demo>
- 最適化：<http://127.0.0.1:18080/optimize>
- 設定：<http://127.0.0.1:18080/settings>

導線：レコメンド → シミュレーション → デモ → 本番 → 最適化

## 停止

トレイアイコン右クリック → 「停止して終了」、または `POST http://127.0.0.1:18080/api/system/shutdown`。

## ファイル配置

- DB：`%LOCALAPPDATA%\TsunagiStock\tsunagi.db`
- ログ：`%LOCALAPPDATA%\TsunagiStock\logs\`
- 監査ログ（SDK）：`~/.futu_trade_audit.jsonl`

## 仕様詳細

実装計画は `C:\Users\kazuh\.claude\plans\tsunagi-stock-dev-moomoo-api-moomooapi-deep-hejlsberg.md` 参照。
