# TSUNAGI-STOCK クイックスタート

セットアップは全て完了しています。あなたが必要なのは **OpenD のインストール → moomoo ログイン → アプリ起動** だけです。

## 実施済みのセットアップ

| 項目 | 状態 |
|--|--|
| Python venv 作成 (`./.venv`) | ✅ 完了 |
| Backend Python 依存インストール (moomoo-api 10.4.6408 含む) | ✅ 完了 |
| Frontend npm 依存インストール | ✅ 完了 |
| Frontend 本番ビルド (`frontend/dist/`) | ✅ 完了 |
| 7-Zip インストール | ✅ 完了 |
| OpenD アーカイブダウンロード+展開 | ✅ 完了 |
| DB マイグレーション (Alembic) | ✅ 完了 |
| ユニットテスト (42件 pass) | ✅ 完了 |
| FX サービス動作確認 (frankfurter.dev で USD/JPY 取得) | ✅ 完了 |
| FastAPI + WebSocket + SPA 配信 動作確認 | ✅ 完了 |

## 残作業（あなたの作業）

### Step 1: OpenD GUI インストール（5分）

ダウンロード済みインストーラを実行してください：

```
C:\Users\kazuh\OneDrive\Desktop\MoomooOpenD\moomoo_OpenD_10.4.6408_Windows\moomoo_OpenD-GUI_10.4.6408_Windows\moomoo_OpenD-GUI_10.4.6408_Windows.exe
```

エクスプローラでダブルクリック、またはこのコマンド：

```powershell
Start-Process "C:\Users\kazuh\OneDrive\Desktop\MoomooOpenD\moomoo_OpenD_10.4.6408_Windows\moomoo_OpenD-GUI_10.4.6408_Windows\moomoo_OpenD-GUI_10.4.6408_Windows.exe"
```

ウィザードに従って完了させてください。`%APPDATA%\moomoo_OpenD\moomoo_OpenD.exe` にインストールされます。

### Step 2: moomoo にログイン

1. インストール後、OpenD GUI が起動します（または手動起動：`%APPDATA%\moomoo_OpenD\moomoo_OpenD.exe`）
2. moomoo ID / メール / 電話番号でログイン
3. 初回はリスク評価アンケートと利用規約に同意
4. 右上に「服务正在运行 / Service is running」表示を確認（127.0.0.1:11111 でリッスン）

### Step 3: アプリを起動

```powershell
cd C:\Users\kazuh\tsunagi-stocks
.\.venv\Scripts\Activate.ps1
python -m tsunagi.main
```

成功時のログ例:
```
INFO  Starting TSUNAGI-STOCK on http://127.0.0.1:18080
INFO  Orchestrator started
```

ブラウザで以下を開きます（既定ルート `/` は本番タブにリダイレクトされます）：
- **http://127.0.0.1:18080/live** — 本番自動売買（メインタブ）
- **http://127.0.0.1:18080/recommend** — レコメンド
- **http://127.0.0.1:18080/simulation** — シミュレーション
- **http://127.0.0.1:18080/demo** — デモ自動売買
- **http://127.0.0.1:18080/optimize** — 最適化
- **http://127.0.0.1:18080/settings** — 設定・口座登録

システムトレイにアイコンが出るので、右クリックで本番・デモ等の各タブを直接開けます。

### Step 4: 口座を登録

`/settings` で「moomoo 口座を自動検出して登録」セクション：

1. **「デモ口座を登録」** ボタン → デモ口座が見つかれば自動登録
2. **「本番口座を登録」** ボタン → 本番口座が見つかれば自動登録（自動売買は OFF で開始）

### Step 5: デモで自動売買開始

`/demo` で「銘柄を追加」：
- 銘柄コード: 例 `US.AAPL`
- 予算（JPY）: 例 ¥150,000 → 自動的に USD ロック (≈$942 at USD/JPY=159)
- TP / SL / DB%: デフォルト 5 / 7 / 5

「追加して取引開始」をクリック → 即座に成行で初期買付 → State Machine が動き出します。

## 動作確認チェックリスト

| 確認 | 期待値 |
|--|--|
| OpenD ステータスバナー | 緑 / 「接続済み」 |
| 上部 USD/JPY バッジ | 数値が表示されている |
| 米国市場ステータス | OPEN / CLOSED が正しく出る |
| 銘柄追加直後 | カードに `保有中` バッジ、株数 > 0 |
| ポジション評価額グラフ | 1分後から線が伸び始める |

## 開発時（HMR で UI を即時更新したい場合）

```powershell
# Terminal 1: backend
cd C:\Users\kazuh\tsunagi-stocks
.\.venv\Scripts\Activate.ps1
python -m tsunagi.main

# Terminal 2: frontend dev server (HMR)
cd C:\Users\kazuh\tsunagi-stocks\frontend
npm run dev
# → http://127.0.0.1:5173 に開く（API/WSは18080にプロキシされる）
```

UI を変更したら `frontend/` で `npm run build` し直すと本番側にも反映されます。

## 停止

- システムトレイアイコン右クリック → 「停止して終了」
- または `curl -X POST http://127.0.0.1:18080/api/system/shutdown`

## トラブル時

- ログ: `%LOCALAPPDATA%\TsunagiStock\logs\tsunagi.log`
- DB: `%LOCALAPPDATA%\TsunagiStock\tsunagi.db` (SQLite WAL)
- 監査ログ (SDK 自動): `~/.futu_trade_audit.jsonl`
- 詳細: [docs/OPERATIONS.md](docs/OPERATIONS.md)

## 安全確認

- ✅ **本番口座への自動発注は物理的に不可能**：`OrderRouter` の `assert_simulate` ハードガード（`test_order_router_real_guard.py` で検証済み）
- ✅ **本番 Trade Unlock 不要**：このアプリは本番では `place_order` を呼ばないため
- ✅ **OpenD 切断時は取引停止**：UI 赤バナーで通知、バッファしない

何か起きたら `python -m tsunagi.main` を Ctrl+C で停止すれば全て止まります。
