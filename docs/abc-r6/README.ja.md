# ABC R6 Web + Linux試験の統合監査候補

固定Git親: `668f66b7c772b5efe4902af005c1785046e30a7f`。
元のWeb候補 `cc1f80d638079f1a` と、その指定APIルート修正
`1e65c6052fc4ecb5` からの変更理由と再現資料。

## 変更の内訳

| 対象 | 理由 |
| --- | --- |
| `backend/server.py`、`backend/abc_daily_plan.py`、`backend/abc_publish.py` | 既存のR6 Web受け渡し経路を取り込み、指定の `GET /api/daytrade/plan` に同じ検証を適用。受け渡しを指定した場合のみ、200の `plan.state` とABC来歴を追加。欠損404・取得／整合失敗503を隠さない。未指定時は従来のPAPER_REVIEW応答。新規注文経路なし。前候補における差分は `abc-route.patch`。 |
| `backend/abc_r6/` | R6固定マニフェストは同じSHAのまま保全。新設 `PORTABILITY_CANDIDATE.json` の許可された2モジュールだけを別PINで読み、R6ローダーの許可を拡張しない。TDnet数値日付・時刻を明示的に解析して遅延 `_strptime` 依存を除く。正式カレンダーは未結合。 |
| `tests/abc_r6/`、`r6-portability-proposed.patch` | Linux互換50件を正規G0/G1と区別して再現。N12は重複を拒否する本体を変えず、正確な例外値を検査。元R6 ZIPは変更しない。HTTPは架空6入力を一回だけ起動した実サーバーで検査。 |
| `src/App.jsx`、`src/main.jsx`、`src/index.css`、`src/components/AbcDailyPlan.jsx`、`src/utils/abcDailyPlan.js` | 監査対象のR6表示・出所表示を保持。ABCページは外部フォントを読み込まず、他画面の既存フォントは保持。 |
| `Dockerfile`、`.dockerignore`、`scripts/abc_candidate.py`、`backend/abc_candidate.json`、`.workflow/abc-r6/candidate.json` | ビルド入力を明示的に絞り、発行用ハッシュとコピーされるファイルを検証。Render設定は変更なし。 |

## Linux再現

- 固定R6受領ZIP SHA-256 `2ddc9d7464f2baf5b6b2811d3dd70351abb349cf72eebb5c84560454cda6a320`。
  展開先はソースツリー外とし、正式配布マニフェスト・26件の一致を先に確認。
- Python 3.12対応の隔離依存先に `pip install -r requirements-render.txt httpx==0.28.1`。
  実注文・実資格情報・製品入力を使わない。任意の接続設定も渡さない。
- `python -B scripts/abc_candidate.py --check`。
  `npm ci --ignore-scripts --no-audit --no-fund` → `npm run build`。
- `python -B tests/abc_r6/run_regression.py`。
  外部の価格・ニュース配信への未モック通信をテスト用のネットワーク境界で断ち、
  ベースの通常テストのアサーションを変更しない。
- `python -B tests/abc_r6/verify_http.py /path/to/r6 /path/to/new-evidence`。
  health、旧応答互換、架空データのPENDING／WAITING_MANUAL、欠損404、
  SHA不一致・取得不能503を実HTTPで確認。子プロセスは同じ試行で停止する。
- Linux 50件は統合ツリーの2ランタイムファイルと1テストファイルを隔離ディレクトリ
  `overlay` にコピーし、
  `python -IBS tests/abc_r6/r6_compat.py /path/to/zen-r6-fixed-26.zip src/data/japanHolidays.json /path/to/overlay`。
  カレンダーは比較用の固定Gitデータで、正式製品のカレンダーバインドではない。
  ハーネスはR6 ZIPと3変更ファイルをピン照合し、通信・ファイル・子プロセスを制限する。
- Windows正式G0/G1は [FORMAL-G0-G1.ja.md](FORMAL-G0-G1.ja.md)。別の正式版・独立レビューが必要。
- Dockerの各ステージに相当する受入は、実Dockerエンジンのビルドと区別する。
  製品6入力なしでは `PRODUCT` 表示を受入根拠にしない。Renderに触れるのは統合合格後のみ。

## 公開リポジトリでの監査候補

Webで直接呼ばないWindows固定エントリのPC固有パス2箇所だけを
無効なプレースホルダーに置換し、Web側の差分ハッシュで固定した。
正式Windowsの原本ZIP・原本マニフェストは変更せず、承認済みの非公開経路で扱う。
このWeb候補をWindowsの正式G0/G1に使用しない。
