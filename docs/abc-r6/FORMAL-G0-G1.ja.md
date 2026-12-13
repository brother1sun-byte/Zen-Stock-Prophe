# Zen Prophet Pro: 正式Windows受入手順（G0 → G1）

**手順の版のみ確定。運用承認・実行済みを意味しない。** 直近のLinux互換50件、
Linuxの架空6入力HTTP、本番に出す実製品6入力、Windows正式テスト50件を別に判定する。

## 0. 入力と候補の固定（足りなければ実行しない）

- 既存R6は26/26・378,277 B、マニフェストSHA-256
  `fe64ce9469e54f87f52f90a13982a7fbb5c213f429ed0b53401b8e6a9c0c6cb3` のまま保全。
  Linux監査ブランチはWindows版の発行に代わらない。
- Windows担当は修正済みの正式候補を別版で発行する。元R6では、`fixed_guard.py:13–37`
  の読取リストに `package-jpx_instrument.py.bytes`、`package-tdnet_index_data.py.bytes`、
  `package-news_input_capture.py.bytes`、`test_retained_news_inputs_fixed.py` がなく、
  `managed_data_entry.py:345–350` の全26件再読取りと矛盾する（静的照合）。
  広いディレクトリは許可せず4件だけを追加し、元の全件SHA再照合を維持する。
- 正式カレンダーは発行元、対象年・完全性、利用権、正規パス、サイズ、SHAを登録。
  実装では照合した固定バイトを明示結合し、未着・誤SHA・不完全年度・対象外パスを拒否する。
  `captureCalendarDataBinding:null` のまま実行しない。単なるファイルの置き換え、
  Linux比較用カレンダーや一時インポート例外の流用は禁止。修正が入った版では
  TDnet数値日時パースとN12の厳密な重複拒否も監査する。
- 正規Windows実行環境・主体、読み書き先、ネットワーク（外向き／loopback）や
  子プロセス遮断の実効証跡を同一候補で確認し、独立したread-only環境でレビュー。
  旧処理・G0/G1出力の衝突がないことを確認。指定Pythonの原PINは
  107,312 B、SHA-256 `5640e9be2fd33d05a1a9ae1228e2354609a69ab831605995ec4e2bd6da8fff5e`。
  別バイナリを使うなら出所・ファイル実体を確認し、正式発行者が別版・別PINを承認。
  一致しないバイナリやLinuxの実体をそのまま代用しない。
- 保有・ニュース・日誌・上抜け（PX06）・研究・候補の6入力は、正規発行ジョブID、版、
  取得／評価時点、原本サイズ・SHA、保管先・利用承認を確認する。正式G1は同梱のTEST_ONLY
  50件を実行し、製品6入力をG1に渡さない。両方が揃って初めて集約判定に進む。

## 1. 保存コマンドを固定（G0とG1に共通）

発行されたWindows版自身のPREPで、`MANAGED_COMMAND.ps1.txt` の手順を使う。
正規割当証拠と、そのWindows時計ドメインで承認された**元のmonotonic期限(ns)**を一度取得。
両段で割当参照・期限・同じ候補の全PINを維持する。別B工程の25/150/1秒枠は流用しない。
作業場所、普通ファイル、再解析ポイントなし、書込み先、起動元を先に確認。
INIやシェル経由で実行し直さない。PowerShellで引数を個別に渡し、指定Pythonを直接起動する。

```text
[候補固定の python.exe, -I, -S, -B, -c,
 照合済み verified_bytes_bootstrap.txt の全文,
 照合済み managed_data_entry.py のBase64, entry SHA256（大文字）,
 entryの正規絶対パス, G0またはG1, 同一候補のmanifest SHA256（大文字）,
 元の期限ns, 正規割当参照, "-"（G0）またはG0結果ファイルSHA256（G1）]
```

`python managed_data_entry.py` として直接起動せず、正式な通常実行の作業場所・権限を使う。
この文書のプレースホルダを架空値で埋めない。

## 2. G0を1回、その証拠が完全ならG1を1回

1. **G0**: 終端引数は `-`。管理経路でPIDの終了・終了コード0を別に確認する。
   stdoutの結果レシート（path・bytes・SHA）を `run-g0/result.json` の再読取と突合する。
   同じmanifest、ガード対照5件、`recordReadbackVerified`、`recordingWithinBudget`、
   `sourcePinsUnchanged`、`stageCompleted` がtrue、`completedCases=0`、
   `budgetExpired`、`applicationLoaded`、`applicationLoadAttempted` がfalse、
   `entryFailure=null`。結果内の `processExitConfirmed=false` は結果書込み時点の値。
   ファイル単体を終了の証拠にしない。失敗・期限切れ・結果不明時はG1を起動しない。
2. **G1**: 同じPREP版・元期限・割当参照で、G0結果ファイルの実SHAを最後の引数にする。
   PIDの実終了・終了コード0と、stdoutレシート・`run-g1/result.json` の再読SHAを突合。
   同manifest、17モジュールの固定PIN、`applicationLoaded`、`producerModulesImported`、
   `allCasesPassed`、`stageCompleted`、`sourcePinsUnchanged` がtrue、
   `budgetExpired=false`、`entryFailure=null`、`firstTestFailure=null`、
   `completedCases=50`、I20/J6/N16/P8全PASS。最初の不合格で止まる仕様なので、
   独自Linux比較の件数や未実行分を移さない。
3. 保全: 固定候補とSHA、正規割当、実行主体、JST開始/終了、境界の実効証拠、
   両PID/終了コード、G0/G1読戻しSHA、ケース内訳。失敗時に同じ操作を無根拠で繰り返さない。
   G1が50/50でも `formalReviewPassed=false`、`ordersAuthorized=false`、
   `wholeTaskAccepted=0` を別途立証する要件は残る。

## 3. 同じ監査対象で製品受入（本番ではない）

承認されたcallerが、同版の実製品6入力を非本番の限定保管先から接続。
`/api/daytrade/plan` の200・`plan.state`・製品由来の証跡を確認し、
欠損404・取得障害503を隔離対照と区別して確認。原本や注文・秘密値を出さない。
Windows正式50、製品API、Linux回帰、同一Gitコミット、Render管理画面情報が揃い、
独立判定が合格してから本番の承認済み手順へ進む。
