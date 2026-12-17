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
| `sources.py` | HTML・PDF・JSONを取得し、読めるテキストへ変換する | URL → `SourceDocument` |
| `crawler.py` | JSONソースをLLMを使わず大会情報へ変換する | `SourceDocument` → `ExtractedEvent` |
| `extractor.py` | HTML・PDF本文をLLMへ渡し、大会情報を構造化する | `SourceDocument` → `ExtractedEvent` |
| `schemas.py` | 入出力データの型、必須項目、日時などを検証する | Pydanticモデル |
| `store.py` | PostgreSQLの重複実行ロックと日程のupsertを行う | `ScheduleRecord` → DB |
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
        Service->>Sources: fetch_source(source_url)
        Sources-->>Service: SourceDocument

        alt JSONソース
            Service->>Crawler: parse_json_schedule(document)
            Crawler-->>Service: ExtractedEvent[]
        else HTMLまたはPDF
            Service->>Extractor: extract_schedule(document)
            Extractor->>OpenAI: 本文 + JSON Schema
            OpenAI-->>Extractor: Structured Output
            Extractor-->>Service: ExtractedEvent[]
        end

        Service->>Service: 日時・状態・信頼度・URLを検証
        Service->>Store: save_schedule_records(records)
        Store->>DB: INSERT ... ON CONFLICT DO UPDATE
        DB-->>Store: 登録件数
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
        +datetime starts_at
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

`ExtractedEvent.starts_at` はタイムゾーン必須です。タイムゾーンがない日時、
中止された大会、信頼度が基準未満の大会、収集対象期間外の大会は保存しません。

## 実行方法

### URL指定モード

必要な環境変数を設定します。

```env
SCHEDULE_IMPORT_MODE=url
SCHEDULE_SOURCE_URLS=https://example.com/events,https://example.com/schedule.pdf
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

毎日午前3時10分に実行するcronの例です。

```cron
10 3 * * * cd /home/ryuichi/work/table-tennis && docker compose exec -T table-tennis-backend uv run python -m jobs.schedule.job
```

cronを設定するホストのタイムゾーンを確認してください。大会日時の抽出では
日本標準時 `Asia/Tokyo` を使用します。

### 公開用 PC で実行する

公開用 PC のリポジトリのルートで実行します。

```bash
APP_VERSION=unused docker compose --env-file .env.prod -f docker-compose.prod.yaml \
  exec -T table-tennis-backend python -m jobs.schedule.job
```

- 公開用のイメージには、ビルドした時点の `jobs/` が入っています。ジョブを変更したら、
  `make prod-deploy VERSION=x.y.z` でイメージを作り直すまで反映されません。
- `.env.prod` の `OPENAI_API_KEY` がコメントアウトされていると、HTML・PDF の収集元は
  すべてエラーになります。
- 開発環境で `.env` を書き換えたときは、コンテナを作り直してから実行します
  （`make restart-backend-container`）。`exec` では `.env` が読み直されません。

## 結果の見方

標準出力に、収集元ごとの結果を JSON で出します。

```json
{
  "started_at": "2026-12-17T07:00:00Z",
  "finished_at": "2026-12-17T07:01:30Z",
  "results": [
    {"source_url": "https://...", "found": 10, "imported": 8, "skipped": 2, "error": null}
  ]
}
```

| 項目 | 意味 |
|---|---|
| `found` | 抽出できた大会の数 |
| `imported` | DB に保存した数 |
| `skipped` | 中止・期間外・確信度不足などで保存しなかった数 |
| `error` | 取得や抽出のエラー。成功なら `null` |

## 終了コード

| 終了コード | 意味 |
|---|---|
| `0` | すべての収集元が正常終了した |
| `1` | 設定不足、重複実行、または一部の収集元でエラーが発生した |

## 今の実装の制限

収集方針（[collection-policy.md](../../documents/features/schedule/collection-policy.md)）で
決めた次の点は、まだ実装していません。

- 一覧ページのリンク先（要項 PDF など）を辿らない。指定した URL の本文だけを読む。
- 日本語のファイル名を含む URL は取得できない（`UnicodeEncodeError`）。
- PDF は pypdf でテキストにしてから LLM に渡す。表形式の PDF は列が崩れ、大会名と日付の対応が取れないことがある。
