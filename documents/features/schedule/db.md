# スケジュール機能の DB

カラムの型・制約はモデル定義を正とする:
[`backend/src/table_tennis_backend/schedule/store.py`](../../../backend/src/table_tennis_backend/schedule/store.py)

このドキュメントには、コードから読み取りにくい「役割・データの出どころ・約束ごと」を書く。

## テーブル: `scheduled_matches`

外部の JSON エンドポイントから取得した大会・試合の予定を保持する。画面の日程タブ（カレンダーアイコン）が表示に使う。

### データの流れ

```mermaid
flowchart LR
  src["外部 JSON<br/>(SCHEDULE_SOURCE_URL)"] --> crawler["crawler.py<br/>crawl_schedule()"]
  crawler -->|正規化| store["store.py<br/>upsert_scheduled_matches()"]
  store --> db[("scheduled_matches")]
  db --> api["GET /schedule"]
  api --> ui["フロント 日程画面"]
  refresh["POST /schedule/refresh"] --> crawler
```

- 書き込みは `POST /schedule/refresh` だけ。画面から手で登録・編集する経路はない。
- 読み出しは `GET /schedule`。`starts_at` の昇順で全件返す。

### 主なカラムの意味

  | カラム | 意味 | 取得元 JSON のキー（左から優先） |
  |---|---|---|
  | `provider_url` | どの取得元から来たか。`SCHEDULE_SOURCE_URL` の値 | （設定値） |
  | `external_id` | 取得元でのイベント ID | `id` / `external_id` / `uuid`。無ければ `"{starts_at}:{title}"` を合成 |
  | `title` | 大会名・試合名（必須） | `title` / `name` / `event_name` / `tournament` |
  | `starts_at` | 開始日時（必須） | `starts_at` / `start_at` / `startTime` / `date` / `scheduled_at` |
  | `venue` | 開催地。無ければ空文字 | `venue` / `location` / `place` |
  | `competition` | 大会区分・リーグ・カテゴリ。無ければ空文字 | `competition` / `league` / `category` |
  | `source_url` | イベント詳細の URL。無ければ `provider_url` と同じ | `url` / `source_url` / `link` |
  | `fetched_at` | 最後に取得・更新した日時 | （DB の `now()`） |

### 約束ごと

- **一意キーは `(provider_url, external_id)`。** 同じ組み合わせが再取得されたら、`title` / `starts_at` / `venue` / `competition` / `source_url` / `fetched_at` を上書きする（PostgreSQL の `ON CONFLICT DO UPDATE`）。
- **取得元から消えたイベントは削除されない。** refresh は upsert のみなので、中止・削除された予定は DB に残り続ける。
- **`external_id` を合成した場合の注意:** 取得元が ID を持たないと `starts_at` と `title` から ID を作るため、日時や名前が変わると別イベントとして新しい行が増える（古い行は残る）。
- **日時はすべてタイムゾーン付き（TIMESTAMPTZ）。** 取得元の値にタイムゾーンが無い場合は UTC として扱う。
- **テーブルの作成・変更は Alembic の版で行う**（[db-migration.md](../../operations/db-migration.md)）。backend の起動時に最新の版まで適用される。

## 未解決・検討中

以下の2点は [collection-policy.md](collection-policy.md) で方針を決定済み（未実装）。

- 画面にはシングル／ダブルス／団体の絞り込みがあるが、種目を表すカラムが無い。`event_type` などの追加を検討する。
- 取得元から消えた予定の扱い（削除する／非表示フラグを付ける）。
