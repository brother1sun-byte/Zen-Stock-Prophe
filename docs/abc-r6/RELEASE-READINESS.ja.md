# ABC R6 正式受入の前提とRender切替手順

このPRは監査用。実注文、マージ、本番デプロイはしない。

## 6入力の由来と受入の区別

| 入力 | この候補でできる操作 | 正式受入に必要な発行側の証拠 |
| --- | --- | --- |
| 保有 | 固定consumerのportfolio_stateで原入力から再生成し、出力SHAを再照合 | 保有の原入力を提供する製品データ管理元、版・許可・取得時点 |
| 日誌 | 同じ固定consumerのjournalで再生成・再照合 | 日誌の正規保存元が確認した原入力、対象版・参照・取得時点 |
| 研究 | 同じ固定consumerのresearchで再生成・再照合 | 研究元が発行した確定入力と根拠資料、採用版・取得時点 |
| 候補 | Web側では保持された入力と出力を照合。原本は再発行しない | 候補バッチの採用済み製品ジョブ、入出力の正規マニフェスト |
| 上抜け（PX06） | Web側ではpreimageとbound cardを照合 | PX06発行ジョブ、カードと対応する取得時入力・同版の参照 |
| ニュース | 取得済みの原本文書を照合。配信元からの取得は行わない | 取得時ニュース原本を保管した採用ジョブ、取得時刻・出所・SHA |

製品側の実在する発行担当／採用ジョブID／正式版は、このPRから確認できない。
候補、PX06、ニュースは、同じ採用版を紐付けるマニフェストと許可済み非本番の保管参照が必要。
ローカル再生成3役割の基礎原本も製品発行が必要。自己生成は原入力の真正性を代替しない。
マニフェストはR6 V4リクエストを書き換えず、外部の発行記録として採用ジョブID、発行版、
共通のinputVersion／時刻、各成果物のSHA・バイト数・保管参照を保持する。

許可済みローカル入力の点検は、`python -B -m tools.abc_input_audit --source <絶対パス>`。
同じバイトから2回計算し、3役割の出力指紋が同一で、保持原本の置換もないことを確認する。
発行や公開はしない。結果は指紋のみ。 `productAccepted` と `publisherAuthenticated` は常にfalse。
合成テストは正式受入、外部発行、公認取引の証拠にしない。

## 正式Windowsの別候補

`python -B -m tools.r6_formal_boundary_candidate --original-zip <承認済み非公開ZIP> --private-output <公開checkout外の新規ディレクトリ>`。
元ZIP、元マニフェストおよび全26ファイルを照合し、元を変更せず別候補を生成する。生成物を公開GitHubへ置かない。

* ガードに不足の4ファイルだけを正確なbasename単位で追加し、別途、カレンダーの固定1ファイルを読取り専用で許可する。隣接ファイル・書込みは許可しない。
* 正式カレンダーは固定basename・サイズ・SHA・年・発行元と版を検証し、その同一bytesをロードする。既存の比較用カレンダーへのフォールバックはしない。終了時に再照合し、G1とG0のカレンダーSHAも一致させる。
* 出力は常に `runReady=false` かつカレンダー結合なし。単にバインディングを書き足しても実行しない。別の承認済みmanifest、正式発行記録、指定Python、独立レビューが必要。発行元名や `complete` の自己申告を真正性とみなさない。
* 50ケースとガードの検証は閉じた試験。Windows G0/G1と64MiB全工程の実測は[正式手順](FORMAL-G0-G1.ja.md)を参照。

## Render本番：未確認のまま実行しない

1. **事前確認**：承認された運用者がSettingsで対象サービス・接続repo/branch・Auto-Deployを、Deploysで現行LiveのIDと完全SHA・直近試行の成否を記録する。直前の健全な成功版がロールバックに使え、データ復旧も試されていることを確認する。画面・個別ID・認証情報は公開PRに書かない。公開healthが200でも接続先やSHAの証明にはならない。
2. **切替**：製品6入力・正式G0/G1・64MiB・独立統合監査が同一の完全SHAで合格した場合のみ。マージ方法でSHAが変われば、実際に配置するSHAを再照合する。承認後、Dashboardの「Deploy a specific commit」で完全SHAを指定する。SHAが選べない、履歴が違う、またはAuto-Deployの変更影響を判断できない場合は中止。ブランチを切り替えず、「Deploy latest」で代用しない。
3. **確認**：事前に許容する待ち時間を決め、DeploysのLive／完全SHAを確認。その後、時間を空けて公開 `/api/health` のHTTP 200、`status=ok`、期待version、`mode=manual_decision_support`、`liveOrdersEnabled=false` を照合し、公開トップを読取りで確認する。ヘルス応答だけで合格にしない。
4. **復旧**：SHA不一致、健全性の失敗、時間超過時は継続しない。承認済みの直前の健全版へDashboard Rollbackし、旧SHAのLiveと同じヘルス・UIを確認する。コードのRollbackはデータを戻さない。手動の特定SHAデプロイとDashboard RollbackはAuto-Deployを無効化するため、復帰の要否は別判断。

### 接続ブランチと稼働SHAの読み取り照合

- 管理画面では対象サービスのURLと照合してから Settings の Repository / Branch を記録する。Deploys で「直近試行」と「現在Live」を分け、LiveのデプロイID・完全なコミットSHA・完了時刻を控える。失敗した最新試行のSHAを稼働版としない。
- 既に承認された参照経路がある場合は、Render公式APIの GET /v1/services/{serviceId} で repo / branch を、GET /v1/services/{serviceId}/deploys で Live の deploy.id / deploy.commit.id を照合できる。GitHubで同じrepoの完全SHAを照合する。設定変更、キーの新規発行、デプロイフックの読み出し・実行は不要。
- 公開 /api/health はサービスの応答と注文無効の確認に使う。応答に完全SHAがなければ、200、version、ヘッダー、リポジトリ内の render.yaml から接続ブランチや稼働SHAを推測しない。

[Renderのサービス参照](https://api-docs.render.com/reference/retrieve-service) /
[Renderのデプロイ一覧](https://api-docs.render.com/reference/list-deploys)

[Renderの特定コミット指定](https://render.com/docs/deploys#deploying-a-specific-commit) /
[Renderのロールバック](https://render.com/docs/rollbacks)

## 独立レビューへの対応

| 指摘 | 対応と限界 |
| --- | --- |
| 製品6入力の出所 | 製品の採用済み発行記録を必須とする。3出力は自己生成できても基礎入力の真正性は未証明。候補／PX06／取得時ニュースも発行・採用の記録待ち。 |
| Linux代替カレンダーとN12 | Web互換試験は別の比較試験として保存。正式Windows候補のN12試験ファイルを原版に戻し、保持したニュース完全リストの重複キー拒否メッセージだけを原試験に合わせた。拒否条件は変えず、他の文脈の診断は同一。正式カレンダーの入手までは正式実行不可のまま。 |
| WebのJSON全量保持 | 既存のV1発行形式を維持し、64KiB単位でハッシュ照合とbase64読込みを行う。発行トークン・generation・内容SHAを保持。処理全体が64MiB以下という意味ではない。 |
| CIの範囲・互換 | CIは通常回帰、分割読取り試験、入力／正式候補の単体、Webビルド。別の実HTTP15項目で旧互換、架空ABCの200／404／503と注文無効を確認。既存のTDnet日付変換は今回変更していない。正式Windowsは別判定。 |

Linuxの近上限合成プローブは `python -B -m tools.probe_abc_handoff_memory`。
V1外側JSONの単一読込みだけを比較し、合成33,467,232 Bを3回、同一デコードSHAで確認。
Python計測ピークは旧125,503,147 B、新25,242,745 B。プロセスRSSは旧最大160,149,504 B、新最大60,227,584 B。
デコード後の製品実データ解析、同時リクエスト、発行工程、Windowsの親子処理は含まない。

### 12/14 Linux Web: reclaim free pages after large ABC reads

- For a decoded handoff of at least 8 MiB, discard its byte references and ask glibc to return already-free allocator pages before the serialized reader accepts the next request. On platforms without the allocator operation this is a no-op. No global allocator tuning, response caching, or Windows R6 changes. Full byte digests, publication generation/recheck, response freshness and order suppression are unchanged.
- Same 32,352,542 B synthetic wire input, four simultaneous HTTP requests, two runs per tree: server RSS max during requests 102,244,352 → 100,990,976 B, and after responses through shutdown 102,338,560 → 90,591,232 B. Alternating same-host baseline/candidate/candidate/baseline: request max 102,330,368 → 101,654,528 B, after responses 102,412,288 → 90,591,232 B (see measured evidence for sampling). The strongest result is lower retained memory, not a meaningful shift of the request peak; this small sample also saw higher max latency.
- The suite repeated three sizes, simultaneous 1/2/4 requests, two rounds: 42/42 normal HTTP responses, race/missing/oversized cases recovered, 22/22 normal ASGI shutdowns. This is Linux RSS on synthetic data and remains above 64 MiB; it does not clear formal Windows acceptance, formal-source publication or Render deployment gates.

### Linux Web：デコード後・計画生成前の空きページ返却
- 8 MiB以上の検証済み原本をデコードした直後、計画生成前にも、既存の任意のLinux/glibc解放処理を呼ぶ。保持中の原本は変更・破棄せず、使用済みで解放されたページだけを返却する。対応しない環境では何もしない。ハッシュ・世代の検証や公開判定、正式Windows入力は変更しない。
- 同一Linuxホスト、合成32,352,542 B、同時4件、旧→新→新→旧で交互に計測した各版2回の最大値は、処理中RSS 97.48→89.20 MiB、応答後86.38→86.45 MiB。計16件HTTP 200、注文無効。応答時間の各版最大は840.0→783.5msだったが、小規模試験であり性能保証ではない。
- 発行側を含む全工程の最大はこの計測では約133 MiBのまま。処理ピークの改善のみで、Linux全工程・正式Windows 64 MiB・製品受入の合格ではない。

### Linux Web: 発行プロセスのHTTP依存分離（2026-12-14）

前版の発行側＋APIのピークは、APIが待機し、発行側が原本を検証・書き出す区間で観測された。大きな原本に加え、ファイル発行プロセスが使用しない FastAPI 等を共有モジュールの読み込み時に保持していた。HTTPルートの登録はWebサーバー側に移し、共有側のHTTPレスポンスはHTTP呼び出し時のみ読み込む。ルート、応答形式・no-store、発行ロック・確定順序、検証・ハッシュ、固定R6資産と原本バイトは変更しない。

同一Linuxホスト・ベース→候補→候補→ベース、6役割29成果物、32,352,542 B、同時4件、各2回の最大サンプル値：

| 指標 | ベース | 候補 |
| --- | ---: | ---: |
| 発行側＋APIのRSS合計 | 133.80 MiB | 114.44 MiB |
| 発行側＋APIのPSS合計 | 119.95 MiB | 104.41 MiB |
| 発行の読み込み初期（両プロセスのRSS合計） | 99.28 MiB | 80.34 MiB |
| API要求区間のRSS | 89.28 MiB | 90.24 MiB |

比較は16/16 HTTP 200・実注文無効、両ルートのHTTP互換15件合格。RSS合計は共有ページを二重計上しうる。PSSは観測できたサンプルのみ。API単体の改善・遅延や64 MiBの上限は証明しない。Windows、正式6原本、G0/G1と独立レビューは別判定。
