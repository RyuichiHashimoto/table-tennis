# 大会日程自動収集ジョブ

公式サイトのHTML・PDF・JSONから卓球大会の日程を取得し、検証後に
PostgreSQLの `scheduled_matches` テーブルへ登録する日次ジョブです。

収集元URLを直接指定する `url` モードと、検索プロンプトをもとにLLMが
Web検索して公式ページを発見する `agent` モードがあります。`agent` モードも
検索結果を直接保存せず、発見したURLを通常の取得・抽出処理へ渡します。

## ファイルと責務

| ファイル | 担当する処理 | 主な入出力 |
|---|---|---|
| `job.py` | コマンドの開始点。終了コードと実行結果を出力する | 環境変数 → JSON形式の実行結果 |
| `service.py` | モード選択、取得、抽出、検証、保存の処理順序を制御する | URLまたはプロンプト → `JobSummary` |
| `discoverer.py` | Web検索を使い、プロンプトから公式収集元URLを発見する | プロンプト → URL一覧 |
| `robots.py` | 収集元サイトの robots.txt を確認し、取得してよいか判定する | URL → 可否 |
| `sources.py` | HTML・PDF・JSONを取得し、読めるテキストへ変換する | URL → `SourceDocument` |
| `crawler.py` | JSONソースをLLMを使わず大会情報へ変換する | `SourceDocument` → `ExtractedEvent` |
| `p4match.py` | P4match の大会一覧をLLMを使わず大会情報へ変換し、指定した都道府県だけ残す | `SourceDocument` → `ExtractedEvent` |
| `njsf.py` | 新日本スポーツ連盟の卓球ページをLLMを使わず大会情報へ変換する。京都・大阪の大会だけ詳細ページを読む | `SourceDocument` → `ExtractedEvent` |
| `ikeda.py` | 池田市卓球協会の大会要項（Excel）をLLMを使わず大会情報へ変換する | `SourceDocument` → `IkedaSchedule` |
| `extractor.py` | HTML・PDF本文をLLMへ渡し、大会情報を構造化する | `SourceDocument` → `ExtractedEvent` |
| `event_format.py` | 種目・団体戦の形式・人数・男女の条件を文字列から読み取り、LLM の結果と合わせる | 文字列・`ExtractedEvent` → `EventFormat` |
| `details.py` | 会場・開始時刻・申込締切日・種目・男女の条件のどれかが一覧に無い大会を、リンク先（要項の PDF など）の情報で補う | `ScheduleRecord` → `ScheduleRecord` |
| `venues.py` | 会場の所在地（都道府県・市区町村）をWeb検索で調べる | `PendingVenue` → `VenueLocation` |
| `places.py` | 会場の位置（緯度経度）を Google の Places API で調べる | 都道府県・市区町村・会場名 → `Place` |
| `prefectures.py` | 都道府県名の一覧と、文字列からの読み取り | 文字列 → 都道府県名 |
| `matching.py` | 大会以外と判定した催しの登録済みの行を探す。また、LLMで読んだ大会を登録済みの大会と照合し、同じ大会なら `external_id` を引き継ぐ | `ScheduleRecord` → `ScheduleRecord` |
| `schemas.py` | 入出力データの型、必須項目、日時などを検証する | Pydanticモデル |
| `store.py` | PostgreSQLの重複実行ロック、参照サイトの読み出しと結果の記録、日程のupsert、本文ハッシュと抽出結果の記録を行う | `ScheduleRecord`・`SourcePageCache` ↔ DB |
| `__init__.py` | 外部へ公開するジョブ関数を定義する | `run_schedule_import` |

Web画面へ日程を返すAPIは、このフォルダではなく
`backend/src/table_tennis_backend/schedule/router.py` が担当します。

## モジュール構成図

```mermaid
flowchart LR
    Scheduler["cron / クラウドスケジューラー"]

    subgraph JobPackage["jobs.schedule"]
        Job["job.py<br/>コマンド開始・終了コード"]
        Service["service.py<br/>処理全体の制御"]
        Discoverer["discoverer.py<br/>Web検索・URL発見"]
        Sources["sources.py<br/>HTML・PDF・JSON取得"]
        Crawler["crawler.py<br/>JSONの決定的変換"]
        Extractor["extractor.py<br/>LLMによる構造化抽出"]
        Schemas["schemas.py<br/>データモデル・検証"]
        Store["store.py<br/>ロック・DB保存"]
    end

    OpenAI["OpenAI Responses API"]
    ExistingStore["backend schedule/store.py<br/>既存upsert処理"]
    PostgreSQL[("PostgreSQL<br/>scheduled_matches")]
    WebAPI["backend schedule/router.py<br/>表示用API"]
    Frontend["schedule画面"]

    Scheduler --> Job
    Job --> Service
    Service --> Discoverer
    Service --> Sources
    Service --> Crawler
    Service --> Extractor
    Service --> Store
    Sources -. validates .-> Schemas
    Crawler -. creates .-> Schemas
    Extractor -. creates .-> Schemas
    Discoverer -. creates .-> Schemas
    Store -. accepts .-> Schemas
    Discoverer --> OpenAI
    Extractor --> OpenAI
    Store --> ExistingStore
    ExistingStore --> PostgreSQL
    PostgreSQL --> WebAPI
    WebAPI --> Frontend
```

## 日次ジョブのシーケンス図

```mermaid
sequenceDiagram
    autonumber
    actor Scheduler as cron / Scheduler
    participant Job as job.py
    participant Service as service.py
    participant Store as store.py
    participant Discoverer as discoverer.py
    participant Sources as sources.py
    participant Crawler as crawler.py
    participant Extractor as extractor.py
    participant OpenAI as OpenAI API
    database DB as PostgreSQL

    Scheduler->>Job: python -m jobs.schedule.job
    Job->>Service: run_schedule_import()
    Service->>Store: schedule_job_lock()
    Store->>DB: pg_try_advisory_lock
    DB-->>Store: ロック取得結果

    alt agentモード
        Service->>Discoverer: discover_sources(prompt)
        Discoverer->>OpenAI: プロンプト + web_search + JSON Schema
        OpenAI-->>Discoverer: 候補URL + Web検索参照元
        Discoverer-->>Service: 照合済みURL[]
    else urlモード
        Service->>Service: 指定URLを使用
    end

    loop 確定した各URL
        Service->>Service: robots.txt を確認（禁止ならこのURLはエラー）
        Service->>Sources: fetch_source(source_url)
        Sources-->>Service: SourceDocument

        alt JSONソース
            Service->>Crawler: parse_json_schedule(document)
            Crawler-->>Service: ExtractedEvent[]
        else HTMLまたはPDF
            Service->>Store: load_source_page_cache(source_url)
            Store-->>Service: 前回の本文ハッシュと抽出結果
            alt 本文と抽出の版が前回と同じ
                Service->>Service: 前回の抽出結果を使う（LLMを呼ばない）
            else 変わった・初回
                Service->>Extractor: extract_schedule(document)
                Extractor->>OpenAI: 本文 + JSON Schema
                OpenAI-->>Extractor: Structured Output
                Extractor-->>Service: ExtractedEvent[]
            end
        end

        Service->>Service: 種類・日時・状態・信頼度・URLを検証
        Service->>Store: load_stored_schedules(source_url)（HTML・PDFのみ）
        Store-->>Service: 登録済みの大会
        Service->>Service: 同じ大会なら external_id を引き継ぐ
        Service->>Store: save_schedule_records(records)
        Store->>DB: INSERT ... ON CONFLICT DO UPDATE
        DB-->>Store: 登録件数
        Service->>Store: save_source_page_cache(cache)（HTML・PDFのみ）
    end

    Store->>DB: pg_advisory_unlock
    Service-->>Job: JobSummary
    Job-->>Scheduler: JSON結果 + 終了コード
```

1つの収集元で失敗しても、残りの収集元は処理します。ただし、失敗を1件でも
含む場合、`job.py` は終了コード `1` を返します。

## データモデルのクラス図

```mermaid
classDiagram
    class SourceDiscovery {
        +DiscoveredSource[] sources
    }

    class DiscoveredSource {
        +str url
        +str title
        +str reason
    }

    class SourceDocument {
        +str source_url
        +str content_type
        +SourceKind kind
        +str text
        +datetime fetched_at
    }

    class ExtractedSchedule {
        +ExtractedEvent[] events
    }

    class ExtractedEvent {
        +str? external_id
        +str title
        +EventKind kind
        +datetime starts_at
        +date? entry_deadline
        +str venue
        +str competition
        +str? detail_url
        +EventStatus status
        +str evidence
        +float? confidence
    }

    class ScheduleRecord {
        +str external_id
        +str title
        +datetime starts_at
        +date? entry_deadline
        +str venue
        +str competition
        +str source_url
        +to_store_dict() dict
    }

    class SourceImportResult {
        +str source_url
        +int found
        +int imported
        +int skipped
        +str? error
    }

    class JobSummary {
        +datetime started_at
        +datetime finished_at
        +SourceImportResult[] results
        +succeeded bool
    }

    SourceDiscovery "1" *-- "0..10" DiscoveredSource
    DiscoveredSource --> SourceDocument : URLを取得
    SourceDocument --> ExtractedSchedule : HTML・PDFを抽出
    ExtractedSchedule "1" *-- "0..*" ExtractedEvent
    ExtractedEvent --> ScheduleRecord : 検証・正規化
    JobSummary "1" *-- "1..*" SourceImportResult
```

## robots.txt の確認

各収集元を取得する前に、そのサイトの `robots.txt` を User-Agent `TT-Analyzer-Schedule/1.0` で
取得し、取得してよいかを確かめます。同じサイトの robots.txt は、1回の実行の中では1度だけ取得します。

| robots.txt の状態 | 扱い |
|---|---|
| 取得が許可されている | 取得する |
| 取得が禁止されている | 取得せず、その収集元はエラー（`robots.txt disallows fetching`） |
| 無い（404 など 401・403 以外の 4xx） | 制限なしとして取得する |
| 401・403 | すべて禁止として扱う |
| サーバのエラー、通信の失敗 | 取得せず、その収集元はエラー |

リダイレクト先のサイトの robots.txt は確認しません（最初の URL のサイトで判定する）。
`Crawl-delay` には、まだ対応していません。同じホストへのアクセス間隔は、新日本スポーツ連盟の詳細ページと、池田市卓球協会の Excel と、大会ごとのリンク先（要項など）を読むときだけ 5 秒あけます。

## 文字コードの判定

HTML・JSON は、次の順に文字コードを試し、誤りなく読めたもので読みます。

1. UTF-8（ISO-2022-JP で使う ESC 文字を含む場合は最後に試す）
2. HTTP の `Content-Type` ヘッダーの `charset`
3. HTML の `<meta>` の `charset`（JSON では見ない）

`Shift_JIS` の宣言は、機種依存文字も読めるよう `cp932` として扱います。どれでも誤りが出る場合は、
宣言された文字コード（無ければ UTF-8）で読み、読めない文字だけを置き換えます。

## 参照サイト（収集元）の管理

収集元は、Web の設定画面「参照サイト」（`/settings/tournaments`）で登録し、DB の `schedule_sources` テーブルに保存します。
URL 指定モードで `--url` を付けずに実行すると、**有効になっている参照サイト**を登録順に処理します。
以前の環境変数 `SCHEDULE_SOURCE_URLS` は廃止しました（[初期値](#参照サイトの初期値)）。

| 画面の項目 | 内容 |
|---|---|
| サイト名・URL・対象地域・メモ | 登録する内容。URL は重複できない |
| 有効／無効 | 無効にすると、収集ジョブで処理しない |
| 最終取得日時・取得状態 | 収集ジョブが参照サイトごとに記録する。「取得失敗」にカーソルを合わせるとエラーの内容、「正常」なら保存件数が出る |

API は `GET/POST /schedule/sources`、`PATCH/DELETE /schedule/sources/{id}` です。
`--url` で渡した URL を処理したときも、同じ URL の参照サイトが登録されていれば、その結果を記録します。

### 公開用での固定

公開用のイメージでは `SCHEDULE_SOURCES_LOCKED=true` になり、収集元を `jobs/schedule/approved_sources.json` に固定します。
DB を書き換えられても、一覧に無いサイトは収集しません。

- 一覧は、開発用 PC の `make release VERSION=x.y.z` が、開発用 DB の**有効な参照サイト**から作ります。手で編集しません。
  差分を確認して `y` を入力すると、コミットしてタグを付けます。push は手動です。
- `POST /schedule/sources` と `PATCH/DELETE /schedule/sources/{id}` は `403` になり、画面にも変更の操作を出しません。
- backend の起動時に、一覧を `schedule_sources` に反映します。一覧に無いサイトは無効にします。
- 「データ読み込み」と `--url` も、一覧にある URL だけを受け付けます。エージェントモードは使えません。
- リダイレクト先は、一覧にあるサイト（サブドメインと、`www.` の有無の違いを含む）だけを許可します。
- 一覧が無い・壊れているときは、イメージのビルドが失敗します。

### 画面からのデータ読み込み

まだ一度も取得していない参照サイト（最終取得が「—」）には、操作に「データ読み込み」が出ます。
押すと、定期実行を待たずにそのサイト 1 件だけを取得します。API は `POST /schedule/sources/{id}/fetch` です。
受付だけを先に返し（`202`）、取得は backend の中で続けます。取得中かどうかは、一覧の `fetching` で分かります。

連続した取得を避けるため、次の場合は API が断ります。定期実行とコマンドラインからの実行には、この間隔の制限はかかりません。

| 場合 | 応答 | `detail.code` |
|---|---|---|
| 取得済み（失敗も含む） | `409` | `already_fetched` |
| 収集が無効 | `409` | `disabled` |
| 別の収集（定期実行を含む）が実行中 | `409` | `busy` |
| 同じ URL の前回の受付から 1 時間たっていない | `429` | `rate_limited` |
| 全体の前回の受付から 1 分たっていない | `429` | `rate_limited` |

- `429` では、待つ秒数を `Retry-After` ヘッダーと `detail.retry_after_sec` で返します。
- 間隔は環境変数 `SCHEDULE_FETCH_URL_COOLDOWN_SEC`（既定 3600）と `SCHEDULE_FETCH_INTERVAL_SEC`（既定 60）で変えられます。単位は秒です。
- 受付時刻は `schedule_fetch_requests` テーブルに URL ごとに残すので、参照サイトを削除して登録し直しても制限は続きます。
- 画面から取得している間に定期実行が始まると、その回の定期実行は重複実行として終了します（終了コード `1`）。
- 取得中かどうかは backend のプロセス内に持つため、backend は 1 プロセスで動かしてください。

### 参照サイトの初期値

Alembic の版 0004 を適用するとき（backend の起動時）に、次の 6 件を有効な参照サイトとして登録します。
2026-12 時点で公開用 PC の `SCHEDULE_SOURCE_URLS` に設定していたもので、版 0004 のファイルに直接書いています
（環境変数は読みません）。新しく作った DB にも同じ 6 件が入ります。
`.env.prod` に残っている `SCHEDULE_SOURCE_URLS` の行は使われないので、消してかまいません。

| 収集元 | URL | 読み方 |
|---|---|---|
| i2unet（大阪） | https://i2unet.com/event/osaka?hl=ja | LLM |
| 堺市（大阪） | https://sakai.h-osaka.jp/101.php | LLM |
| three-star（大阪） | https://three-star-llc.com/collections/osaka | LLM |
| 箕面市 秋季大会要項（PDF） | https://www.city.minoh.lg.jp/sports/news/documents/r8aki_04takkyu_youkou.pdf | LLM |
| P4match（大阪・京都） | https://p4match.com/game/game_list.php?mode=legacy&kind=1 | LLM を使わない（下記） |
| 東淀川卓球協会 | https://sites.google.com/view/higashiyodogawa-tta2/%E8%A9%A6%E5%90%88%E5%86%85%E5%AE%B9 | LLM |

- 東淀川卓球協会のページ名は日本語（「試合内容」）なので、URL は**パーセントエンコードしたもの**を登録します。日本語のまま登録すると取得できません。
- 開発用では、参照サイトの変更は次に収集ジョブが動いたときに反映されます。公開用へは `make release` とデプロイで反映します（[公開用での固定](#公開用での固定)）。

## P4match の一覧（LLM を使わない）

P4match の旧形式の一覧（`https://p4match.com/game/game_list.php?mode=legacy&kind=1`）は、全国の卓球大会
（約 1,300 行、約 1MB）を 1 ページに並べた HTML です。LLM に渡すと費用がかかるので、`p4match.py` が
各行の属性から直接読み取ります。

| 読み取る内容 | 元にするもの |
|---|---|
| 都道府県 | 行の `data-city`（JIS の都道府県コード。26=京都府、27=大阪府） |
| 日付 | 行の `data-date`（年つき） |
| 開始時刻 | 表に表示されている時刻（`data-date` の時刻は開始の 30 分前なので使わない） |
| 大会名・会場・種目 | 表のセル |
| 詳細ページ | `game_detail.php?id=…` のリンク。`external_id` は `p4match-<id>` |

- 残す都道府県は `SCHEDULE_P4MATCH_PREFECTURES`（カンマ区切りの番号）で変えられます。省略すると `26,27`（京都府・大阪府）です。
- 同じ大会が一覧に 2 回載っていることがあるので、1 件にまとめます。
- `kind=1` は卓球です（`kind=2` はラージボール卓球）。
- 新形式の一覧（`game_list.php`）は、ブラウザの JavaScript で大会を読み込むため使えません。
- 種目の欄（混S・混W・混P・女S）が空の大会だけ、大会ページの「種目」「性別」を読みます。5 秒ずつあけて 1 回に 10 件までで、
  前に読んだ大会は登録済みの値を使います。混S は「男女不問」とし、混W・混P は男女のペアが要るのか分からないので「不明」とします。
- 本文ハッシュの記録（次の節）は行いません。JSON と同じく、毎回読み直します。

## 新日本スポーツ連盟の卓球ページ（LLM を使わない）

`https://www.njsf.net/zenkoku/tabletennis/` には全国の大会が並びますが、一覧にあるのは大会名・開催日・リンクだけです。
`njsf.py` が京都府・大阪府の大会を選び、その**詳細ページだけ**を 5 秒ずつあけて読みます。

| 読み取る内容 | 元にするもの |
|---|---|
| 都道府県 | 一覧の行の class（`eo-event-venue-kyoto`・`eo-event-venue-osaka`）。class が無い行だけ URL の末尾（`2027-0128osaka` など）で判定する |
| 大会名・開催日・開始時刻 | 一覧の行。時刻が無ければ 0:00 とする |
| 会場・種目 | 詳細ページの「会場：」「競技種目：」「種目：」の行 |
| 申込締切日 | 詳細ページの「申込締切：」、無ければ「申込期間：」の最終日。年が無ければ、開催日以前で最も近い年とする |
| `external_id` | `njsf-<詳細ページの URL の末尾>` |

- 初期値には入っていないので、設定画面の「参照サイト」で上の URL を登録します。
  この処理が入った版を**デプロイしてから**登録してください。古い版では全国の大会が LLM で読み取られます。
- 読めない詳細ページがあると、その大会だけ保存せず、参照サイトの状態を「取得失敗」にしてエラーに URL を残します。
  読めた大会は保存します。
- 大会名に「中止」「延期」を含む大会は保存しません。
- 本文ハッシュの記録（次の節）は行いません。毎回読み直します。

## 池田市卓球協会の大会要項（Excel、LLM を使わない）

`https://www.ikeda.in/index.php?youkou-` には、年度ごとの大会要項の Excel へのリンクだけがあります。
`ikeda.py` が、リンクの文字に「大会要項」を含む `.xlsx` を 5 秒あけて取得し、`openpyxl` で読みます。

| 読み取る内容 | 元にするもの |
|---|---|
| 大会名・開催日・会場・種目・申込締切日 | 「入力用」シートの表（見出しの名前で列を探す） |
| 開始時刻 | 大会ごとの要項シートの「日時」「日程」の行（「９時　～　開会式」など）。大会名と開催日が一致するものだけ使い、無ければ 0:00 とする |
| 会場の所在地 | 「入力用」シートの下にある住所の表。住所が池田市の会場は「大阪府池田市」と記録し、Web 検索をしない |
| `external_id` | `ikeda-<年度と大会名のハッシュ>`。年度の中で開催日が変わっても上書きする |

- 初期値には入っていないので、この処理が入った版を**デプロイしてから**、設定画面の「参照サイト」で上の URL を登録します。
  Excel の URL は年度で変わるので、登録しないでください。
- 日付が空・未定の行は読み飛ばします。大会名に「講習会」「練習会」「教室」を含む行は大会以外として保存しません。
- リンク・シート・見出しが見つからないときや、日付を読めないときは、参照サイトの状態を「取得失敗」にします。
- 住所の表に無い会場は、ほかの収集元と同じく Web 検索で所在地を調べます（API の費用がかかる）。
- 本文ハッシュの記録は行いません。毎回読み直します。

## リンク先（要項など）からの補完

LLM で読む収集元で、**今後の大会の会場・開始時刻・申込締切日・種目・男女の条件のどれかが一覧に無い**ときは、大会ごとのリンク先（PDF・HTML）を LLM で読んで補います（`details.py`）。

- リンク先に**同じ開催日**の大会が載っているときだけ使い、**空欄の項目だけ**を埋めます。大会名・開催日は変えません。
  種目ごとに分かれた同じ大会は、最も早い開始時刻と、最も遅い締切日を使います。開催日より後の締切日は使いません。
  同じ日に複数の大会があり、どれか決められないときは補いません。
- 試合開始時刻が書かれていない大会には、**最も早い受付開始時刻**を入れます。日程画面には日付だけを表示し、時刻は表示しません。
- 読むのは収集元と**同じホスト**のリンクだけです（Google Drive などは読まない）。robots.txt も確認します。
- 1 件ごとに 5 秒あけ、収集元 1 件につき 1 回の実行で 10 ページまで読みます。超えた分は、まだ読んでいないもの、
  前に読んでから長いものの順に、次の回以降で読みます。
- リンク先は毎回取得し、本文が前回と同じなら LLM を呼びません（次の節の `schedule_source_pages` に、リンク先の URL で記録する）。
- リンク先を読めないときも大会は保存し、参照サイトの状態を「取得失敗」にしてエラーに URL を残します。登録済みの会場・時刻・締切日・種目などは空で上書きしません。
- 文字を取り出せない画像だけの PDF は読めません。
- i2unet と P4match は対象外です（P4match の種目は、上の節のとおり LLM を使わずに補う）。

## 種目・団体戦の形式・男女の条件

全部の収集元で、次の 4 項目を保存します（`event_format.py`）。**書かれていないことは推測せず、不明のまま**にします。

| 項目 | 値 |
|---|---|
| `event_types` | `singles`・`doubles`・`team` の配列。団体戦の中で行うシングルス・ダブルスは数えない。不明なら空 |
| `team_format` | 試合順が分かれば `DSS`、本数だけなら `2D1S`。W は D にそろえる。不明なら空文字 |
| `team_size` | 1 チームの人数（`3〜6人` など）。不明なら空文字 |
| `gender_rule` | `open`（男女を問わない）・`men`（男性だけで出られる部がある）・`mixed`（女性が必ず要る）・`women`（女性だけ）・`unknown` |

- LLM は、分からない試合順まで `DSS` のように決めることがあります。根拠として引用した原文（`evidence`）に形式が書かれていれば、
  そこからプログラムで読み直した値を使います。
- 日程画面の一覧に出さないのは `mixed` と `women` だけです。`unknown` は「要確認」と付けて出します。

## 会場の所在地（Web 検索）

収集のあと、処理した収集元の会場のうち所在地をまだ調べていないものを、OpenAI の Web 検索で調べます（`venues.py`）。
結果は `schedule_venues` テーブルに残し、同じ収集元の同じ会場は二度調べません。

- **費用:** 新しい会場 1 件につき API を 1 回呼びます（検索は最大 3 回）。1 回の実行で調べるのは 30 会場までで、残りは次の回に調べます。
- 対象は、画面に出る今後の大会の会場だけです。
- P4match と新日本スポーツ連盟は、一覧にある都道府県を使います。検索結果の都道府県がこれと違えば採用しません。
- 検索で実際に参照したページを根拠に示せない回答は採用せず、不明として記録します（画面では、分かっている都道府県だけか「所在地不明」）。不明だった会場は 30 日後に調べ直します。
- API のエラーで調べられなかった会場は記録せず、次の回に調べます。3 件続けて失敗したら打ち切ります。
- 失敗しても日程の保存と終了コードには影響しません。件数とエラーは実行結果の `venues` に出ます。
- モデルは `SCHEDULE_AGENT_MODEL`、無ければ `OPENAI_MODEL` を使います。
- 間違った所在地を直すときは、`schedule_venues` の該当する行を消すと次の回に調べ直します。`city` を直接書き換えてもかまいません。

## 会場の位置（Google の Places API）

所在地を調べたあと、日程の地図に出す会場の位置を調べます（`places.py`）。`GOOGLE_PLACES_API_KEY` が無ければ調べません。

- **検索は会場ごとに 1 度だけです。** 「都道府県 市区町村 会場名」で検索した 1 位の `place_id` を `venue_places` テーブルに残し、次の回からはそれを使います。
- 1 位が施設でないときや、住所の市区町村が会場の所在地と違うときは採用しません。`place_id` を空にして登録し、自動では検索し直しません。
- 緯度経度は Google の規約で 30 日までしか保存できません。14 日を過ぎたら `place_id` を指定して取り直し、取り直せなければ 22 日を過ぎた時点で消します。**週 1 回は収集を実行してください。**
- 市区町村が不明な会場は、所在地が分かるまで検索しません。
- 失敗しても日程の保存と終了コードには影響しません。件数とエラーは実行結果の `places` に出ます。
- 取得した位置は、Google マップ以外の地図に載せられません。

間違った位置を直すときは、[Place ID Finder](https://developers.google.com/maps/documentation/javascript/examples/places-placeid-finder) で正しい番号を調べ、`place_id` を書き換えます。次の回に位置を取り直します。

```sql
UPDATE venue_places SET place_id = '正しい番号'
WHERE prefecture = '大阪府' AND city = '吹田市' AND venue = '吹田卓球センター';
```

検索からやり直すときは、該当する行を消します。

## LLM 抽出の省略（本文ハッシュ）

HTML・PDF の収集元では、取り出した本文のハッシュと抽出結果を `schedule_source_pages`
テーブルに記録します。次の回で**本文のハッシュと抽出の版の両方が前回と同じなら**、
LLM を呼ばずに前回の抽出結果を使います。

| カラム | 内容 |
|---|---|
| `url` | 収集元の URL（主キー） |
| `content_hash` | 取り出した本文の SHA-256。HTML の書き方だけが変わっても値は変わらない |
| `extractor_version` | モデル名・指示・出力形式・分割サイズから作る値。どれかを変えると抽出し直す |
| `extracted_events` | 抽出した大会の一覧（JSON）。大会が 0 件でも記録する |
| `last_fetched_at` | 最後に取得した日時 |
| `last_extracted_at` | 最後に LLM で抽出した日時 |

- 記録は、大会を `scheduled_matches` に保存し終えてから行います。途中で失敗した回は記録されず、
  次の回で抽出し直します。
- 前回の抽出結果を使った回も、大会は `scheduled_matches` に保存し直します。
- JSON の収集元は LLM を使わないので、記録しません。
- テーブルは Alembic の版 0002 で作られ、backend の起動時に適用されます。
- 強制的に抽出し直したいときは、その URL の行を `schedule_source_pages` から削除します。

`ExtractedEvent.starts_at` はタイムゾーン必須です。タイムゾーンがない日時、
中止された大会、信頼度が基準未満の大会、収集対象期間外の大会は保存しません。
`kind` が `other` のもの（講習会・練習会・教室・レッスン・体験会など）も保存しません。HTML・PDF では LLM が判定し、
迷う場合は大会（`tournament`）として残します。JSON・P4match・新日本スポーツ連盟は LLM を使わないので、すべて大会として扱います。
`kind` が `restricted` のもの（参加者が市内在住・在勤・在学者、地区外の人が登録できない協会の登録者、予選通過者・代表・招待選手などに限られる大会）も
保存しません。連盟に登録すれば地区外の人も出られる大会と、参加資格が書かれていない大会は `tournament` として残します。
一覧に参加資格が無くても、会場や開始時刻などを補うために読んだ要項に書かれていれば除きます。判定するのは LLM を使う収集元だけです。
池田市卓球協会は、大会名の文字で判定します。
以前に大会として保存した行のうち、同じ収集元・同じ開催日・同じ名前の催しが `other` か `restricted` と判定されたものは、
収集のたびに**自動で非表示**にします（行は残す）。日程画面で「表示に戻す」を押した行は、その後も非表示にしません。
`entry_deadline`（申込締切日）は、書かれていない場合と、開催開始日より後の日付の場合は null にします。

## 二重登録の防止（登録済みの大会との照合）

HTML・PDF の収集元には大会の ID が無いことが多く、LLM が読み直すと大会名や会場の書き方が少し変わります。
同じ大会を二重に登録しないよう、保存の前に**同じ収集元・同じ開催日（日本時間）**の登録済みの大会と照合し、
同じ大会なら新しい行を作らずに上書きします（`matching.py`）。

1. `external_id` が同じ
2. 大会名が同じ（全角・半角、大文字・小文字、空白の違いは無視する）
3. かっこ内を除いた大会名が同じ（例:「みのりちゃんリーグ」と「みのりちゃんリーグ（男女リーグ）」）

- 会場は書き方が変わりやすいので比べません。
- 相手を 1 件に絞れない場合と、両方のかっこ内が違う場合（「（一般）」と「（高校）」など）は、別の大会として登録します。
  「（レディース）」と「（レディース大会）」のように一方が他方を含み、数字も同じなら、書き方の違いとみなします。
- 開催日が変わった大会と、別の収集元に載った同じ大会は、まとめません。
- すでに二重に登録されている行は、自動では消えません。
- JSON・P4match・新日本スポーツ連盟は収集元の ID を、池田市卓球協会は年度と大会名から作る ID を使うので、照合しません。

## 実行方法

### URL指定モード

収集元は設定画面の参照サイトから読みます。環境変数は次のものを設定します。

```env
SCHEDULE_IMPORT_MODE=url
OPENAI_API_KEY=...
```

`OPENAI_API_KEY` はHTML・PDFを処理するときに必要です。JSONソースだけを処理する
場合は、LLMを呼び出しません。API のクレジットが残っている必要があります。

抽出に使うモデルは `OPENAI_MODEL` で変えられます。省略すると `gpt-6-luna` です
（`gpt-4.1` は 2027-01-14 に API での提供が終わるため切り替えた）。
`OPENAI_MODEL` は**試合動画の解析と共有の変数**なので、設定すると動画解析のモデルも変わります。

Docker Composeで実行します。

```bash
make run-schedule-job
```

コマンドラインからURLを渡すこともできます。

```bash
docker compose exec -T table-tennis-backend \
  uv run python -m jobs.schedule.job \
  --mode url \
  --url https://example.com/events
```

### エージェントモード

```env
SCHEDULE_IMPORT_MODE=agent
SCHEDULE_SEARCH_PROMPT=日本国内で今後開催される公式卓球大会の日程ページを探してください
SCHEDULE_ALLOWED_DOMAINS=jtta.or.jp,tleague.jp
OPENAI_API_KEY=...
```

エージェントモードのモデルは `SCHEDULE_AGENT_MODEL`、次に `OPENAI_MODEL` で変えられます。
省略すると `gpt-6-luna` です。**`gpt-6-luna` で Web 検索（`web_search`）が使えるかは未確認**です。

`SCHEDULE_ALLOWED_DOMAINS` は省略できますが、誤った収集元を減らすため、対象となる
公式ドメインが分かる場合は指定してください。スキームやパスは付けず、ホスト名だけを
指定します。

コマンドラインからも実行できます。

```bash
docker compose exec -T table-tennis-backend \
  uv run python -m jobs.schedule.job \
  --mode agent \
  --prompt "日本国内で今後開催される公式卓球大会の日程ページを探してください" \
  --allowed-domain jtta.or.jp \
  --allowed-domain tleague.jp
```

エージェントが返したURLは、OpenAIのWeb検索が実際に参照したURLとの照合後に
使用します。さらに、プライベートIP、認証情報を含むURL、許可ドメイン外への
アクセスとリダイレクトを拒否します。

公開用 PC で定期的に実行する方法は、[週 1 回自動で実行する（cron）](#週-1-回自動で実行するcron) を見てください。

### 公開用 PC で実行する

公開用 PC のリポジトリのルートで実行します。

```bash
make prod-run-schedule-job
```

- `make run-schedule-job` は開発環境用です。公開用 PC では `service "table-tennis-backend" is not running` になります。
- 公開用のイメージには、ビルドした時点の `jobs/` が入っています。ジョブを変更したら、
  `make prod-deploy VERSION=x.y.z` でイメージを作り直すまで反映されません。
- `.env.prod` の `OPENAI_API_KEY` がコメントアウトされていると、HTML・PDF の収集元は
  すべてエラーになります。
- `.env.prod` を書き換えたときは、backend のコンテナを作り直してから実行します。`exec` では読み直されません。
  イメージは作り直さなくてよいです。`APP_VERSION` には、いま動かしている版を書きます。

  ```bash
  APP_VERSION=0.3.0 docker compose --env-file .env.prod -f docker-compose.prod.yaml \
    up -d --no-build --force-recreate table-tennis-backend
  ```

- 開発環境で `.env` を書き換えたときは、`make restart-backend-container` でコンテナを作り直します。

### 週 1 回自動で実行する（cron）

公開用 PC の cron で、**毎週月曜日**の午前 3 時 10 分に実行します。

1. リポジトリの絶対パスとタイムゾーンを確かめます。

   ```bash
   cd <リポジトリのフォルダ>      # 山かっこごと実際の場所に置き換える
   pwd                           # 表示された絶対パスを手順 3 で使う
   which docker                  # docker の場所（多くは /usr/bin/docker）
   timedatectl | grep "Time zone"
   ```

   cron はこの PC のタイムゾーンで時刻を解釈します。`Asia/Tokyo` でなければ、
   手順 3 の行の上に `CRON_TZ=Asia/Tokyo` の行を足します。

2. ログを置くフォルダを作ります。

   ```bash
   mkdir -p ~/logs
   ```

3. `crontab -e` を開き、末尾に次の 1 行を足して保存します。`/home/pachi/table-tennis` は手順 1 の `pwd` の結果に、
   `/usr/bin/docker` は `which docker` の結果に置き換えます。

   ```cron
   10 3 * * 1 cd /home/pachi/table-tennis && APP_VERSION=unused /usr/bin/docker compose --env-file .env.prod -f docker-compose.prod.yaml exec -T table-tennis-backend python -m jobs.schedule.job >> $HOME/logs/schedule-job.log 2>&1
   ```

   | 部分 | 意味 |
   |---|---|
   | `10 3 * * 1` | 毎週月曜日の 3 時 10 分に動く（左から 分・時・日・月・曜日。曜日は 0=日曜 … 6=土曜） |
   | `/usr/bin/docker` | cron は `PATH` が狭いので、docker をフルパスで書く |
   | `-T` | cron には端末が無いので必要 |
   | `>> … 2>&1` | 結果の JSON とエラーをログファイルに追記する |

   収集元は設定画面の参照サイト（有効なもの）から読むので、引数は要りません。

4. 登録と結果を確かめます。

   ```bash
   crontab -l                              # 登録した行が表示されるか
   tail -n 50 ~/logs/schedule-job.log      # 月曜日の 3 時 10 分を過ぎてから結果を見る
   ```

   曜日を変えたいときは、最後の `1` を変えます（例: 土曜日なら `10 3 * * 6`）。
   すぐに試したいときは、一時的に時刻を数分後・毎日（例: 今が 14:00 なら `5 14 * * *`）にして登録し、
   動いたら元に戻します。

注意点:

- 前回の実行がまだ終わっていなければ、ジョブは DB のロックを取れずにすぐ終わります（終了コード `1`）。二重には保存されません。
- `.env.prod` を変えたら、backend のコンテナを作り直します（上の `up -d --no-build --force-recreate`）。cron の行は変えなくてよいです。
- 新しい版をデプロイしても、cron の行は変えなくてよいです（動いているコンテナで実行するため `APP_VERSION=unused` のままでよい）。

## 結果の見方

標準出力に、収集元ごとの結果を JSON で出します。

```json
{
  "started_at": "2026-12-17T07:00:00Z",
  "finished_at": "2026-12-17T07:01:30Z",
  "results": [
    {"source_url": "https://...", "found": 10, "imported": 8, "skipped": 2, "llm_skipped": true, "error": null}
  ]
}
```

| 項目 | 意味 |
|---|---|
| `found` | 抽出できた大会の数 |
| `imported` | DB に保存した数 |
| `skipped` | 大会以外（講習会・練習会など）・参加者が限られる大会・中止・期間外・確信度不足などで保存しなかった数 |
| `llm_skipped` | 本文が前回と同じだったため、LLM を呼ばずに前回の抽出結果を使ったら `true` |
| `error` | 取得や抽出のエラー。成功なら `null` |

## 終了コード

| 終了コード | 意味 |
|---|---|
| `0` | すべての収集元が正常終了した |
| `1` | 設定不足、重複実行、または一部の収集元でエラーが発生した |

## 今の実装の制限

収集方針（[collection-policy.md](../../documents/features/schedule/collection-policy.md)）で
決めた次の点は、まだ実装していません。

- 一覧ページのリンク先（要項 PDF など）を辿らない。指定した URL の本文だけを読む（新日本スポーツ連盟の詳細ページと池田市卓球協会の Excel を除く）。
- 日本語のファイル名を含む URL は取得できない（`UnicodeEncodeError`）。
- PDF は pypdf でテキストにしてから LLM に渡す。表形式の PDF は列が崩れ、大会名と日付の対応が取れないことがある。
