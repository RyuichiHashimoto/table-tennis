# スケジュール機能の DB

カラムの型・制約はモデル定義を正とする:
[`backend/src/table_tennis_backend/schedule/store.py`](../../../backend/src/table_tennis_backend/schedule/store.py)

このドキュメントには、コードから読み取りにくい「役割・データの出どころ・約束ごと」を書く。

## テーブル: `scheduled_matches`

参照サイト（収集元）から収集ジョブが取得した大会・試合の予定を保持する。画面の日程タブ（カレンダーアイコン）が表示に使う。

### データの流れ

```mermaid
flowchart LR
  settings["設定画面 参照サイト"] -->|"/schedule/sources"| sources[("schedule_sources")]
  sources -->|有効な URL| job["収集ジョブ<br/>jobs/schedule"]
  job -->|正規化| store["store.py<br/>upsert_scheduled_matches()"]
  store --> db[("scheduled_matches")]
  job -->|最終取得日時・取得状態| sources
  db --> api["GET /schedule"]
  api --> ui["フロント 日程画面"]
```

- 書き込みは収集ジョブ（[jobs/schedule/README.md](../../../jobs/schedule/README.md)）だけ。画面から大会を手で登録・編集する経路はない（非表示の設定だけは `PATCH /schedule/{id}` で変えられる）。
  以前の `POST /schedule/refresh` は廃止した。
- 読み出しは `GET /schedule`。`starts_at` の昇順で返す。
  申込締切日（`entry_deadline`）を過ぎた大会は除く。締切日が不明な大会は、開催開始日を過ぎたら除く。
  どちらも日本時間で判定し、当日は表示する。除いた大会も DB には残る。
  `hidden` が true の大会と、参照サイトが無効・未登録の大会も除く。`GET /schedule?hidden=true` なら、非表示にした大会だけを返す。

### 主なカラムの意味

  | カラム | 意味 | 取得元 JSON のキー（左から優先） |
  |---|---|---|
  | `provider_url` | どの取得元から来たか。参照サイトの URL | （参照サイト） |
  | `external_id` | 取得元でのイベント ID | `id` / `external_id` / `uuid`。無ければ詳細 URL・大会名・開催日・会場から作ったハッシュ |
  | `title` | 大会名・試合名（必須） | `title` / `name` / `event_name` / `tournament` |
  | `starts_at` | 開始日時（必須） | `starts_at` / `start_at` / `startTime` / `date` / `scheduled_at` |
  | `entry_deadline` | 申込締切日。部門ごとに違う場合は最も遅い日。不明なら NULL | `entry_deadline` / `application_deadline` / `deadline` |
  | `venue` | 開催地。無ければ空文字 | `venue` / `location` / `place` |
  | `prefecture` | 収集元に書かれている開催地の都道府県。無ければ空文字 | （P4match・新日本スポーツ連盟の一覧、または `venue` の文字） |
  | `competition` | 大会区分・リーグ・カテゴリ。無ければ空文字 | `competition` / `league` / `category` |
  | `source_url` | イベント詳細の URL。無ければ `provider_url` と同じ | `url` / `source_url` / `link` |
  | `event_types` | 種目の配列（`singles` / `doubles` / `team`）。不明なら空 | （大会名・区分・要項の文字） |
  | `team_format` / `team_size` | 団体戦の形式（`DSS`・`2D1S`）と 1 チームの人数。不明なら空文字 | （同上） |
  | `gender_rule` | 男女の条件。`mixed`（女性が必要）と `women` の大会は、画面の一覧から外す。不明なら `unknown` | （同上） |
  | `hidden` | 非表示の設定。NULL は未設定（表示する）、true は非表示、false は画面で表示に戻したもの。upsert では変えない | （画面・収集ジョブ） |
  | `fetched_at` | 最後に取得・更新した日時 | （DB の `now()`） |

### 約束ごと

- **一意キーは `(provider_url, external_id)`。** 同じ組み合わせが再取得されたら、`title` / `starts_at` / `entry_deadline` / `venue` / `prefecture` / `competition` / `source_url` / 種目などの 4 項目 / `fetched_at` を上書きする（PostgreSQL の `ON CONFLICT DO UPDATE`）。
- **取得元から消えたイベントは削除されない。** refresh は upsert のみなので、中止・削除された予定は DB に残り続ける。
- **`external_id` を合成した場合の注意:** 取得元が ID を持たないと詳細 URL・大会名・開催日・会場から ID を作る。HTML・PDF の取得元では、書き方が少し変わっても同じ行を更新するよう、保存の前に登録済みの大会と照合して ID を引き継ぐ（[二重登録の防止](../../../jobs/schedule/README.md#二重登録の防止登録済みの大会との照合)）。開催日が変わった場合は、別イベントとして新しい行が増える（古い行は残る）。
- **日時はすべてタイムゾーン付き（TIMESTAMPTZ）。** 取得元の値にタイムゾーンが無い場合は UTC として扱う。
- **テーブルの作成・変更は Alembic の版で行う**（[db-migration.md](../../operations/db-migration.md)）。backend の起動時に最新の版まで適用される。

種目などの 4 項目は版 0011 で追加した。読み取り方は [jobs/schedule/README.md](../../../jobs/schedule/README.md#種目団体戦の形式男女の条件) を参照。
既存の大会は不明として始まり、次の収集で埋まる。

## テーブル: `schedule_sources`

大会日程の参照サイト（収集元）。設定画面「参照サイト」（`/settings/tournaments`）で登録・編集・削除し、
収集ジョブは `enabled` が true の行の URL を処理する。

| カラム | 意味 |
|---|---|
| `name` / `url` / `region` / `memo` | 画面で入力する内容。`url` は一意 |
| `enabled` | false なら収集ジョブで処理しない |
| `last_fetched_at` | 収集ジョブが最後に処理した日時。NULL なら画面から「データ読み込み」ができる |
| `last_status` | 最後の結果。`ok` か `error`。まだ処理していなければ NULL |
| `last_error` | `error` のときのエラーの内容 |
| `last_imported` | `ok` のときに `scheduled_matches` に保存した件数 |

- 版 0004 で作った。初期値として、2026-12 時点の収集元 6 件を登録する（版のファイルに直接書いている。環境変数 `SCHEDULE_SOURCE_URLS` は廃止）。
- 参照サイトを無効にする・削除すると、取得済みの大会は日程画面に出なくなる。`scheduled_matches` の行は残るので、同じ URL を有効にすれば再び出る。

## テーブル: `schedule_fetch_requests`

設定画面の「データ読み込み」（`POST /schedule/sources/{id}/fetch`）を最後に受け付けた時刻。連続した取得を断るために使う
（[制限の内容](../../../jobs/schedule/README.md#画面からのデータ読み込み)）。

| カラム | 意味 |
|---|---|
| `url` | 参照サイトの URL（主キー） |
| `requested_at` | 取得を受け付けた日時。取得の完了日時ではない |

- 版 0007 で作った。参照サイトを削除して登録し直しても制限が続くよう、`schedule_sources` の行とは関連付けない。
- 制限の判定に使わなくなった古い行は、次の受付のときに消す。

## テーブル: `schedule_venues`

Web 検索で調べた会場の所在地（[調べ方](../../../jobs/schedule/README.md#会場の所在地web-検索)）。
`GET /schedule` は `scheduled_matches` と結び付けて、`prefecture`・`city` を返す（不明なら空文字）。

| カラム | 意味 |
|---|---|
| `provider_url` / `venue` / `known_prefecture` | 主キー。`scheduled_matches` の `provider_url` / `venue` / `prefecture` と同じ値 |
| `prefecture` / `city` | 調べた都道府県と市区町村（政令指定都市は区まで）。不明なら空文字 |
| `evidence_url` | 住所を確認したページ |
| `looked_up_at` | 最後に調べた日時 |

- 版 0008 で作った。「市民体育館」のような同じ名前の別会場を取り違えないよう、収集元ごとに持つ。

## テーブル: `venue_places`

会場の Google の場所の番号（`place_id`）と緯度経度（[調べ方](../../../jobs/schedule/README.md#会場の位置google-の-places-api)）。
`GET /schedule` は `latitude`・`longitude` として返す（不明なら null）。

| カラム | 意味 |
|---|---|
| `prefecture` / `city` / `venue` | 主キー。`GET /schedule` が返す都道府県・市区町村・会場名と同じ値 |
| `place_id` | Google の場所の番号。無期限に保存してよい。検索で決められなかった会場は空文字 |
| `searched_at` | 会場名で検索した日時 |
| `latitude` / `longitude` | 緯度経度。Google の規約で 30 日までしか保存できないので、期限の前に取り直すか消す |
| `located_place_id` | 緯度経度を取ったときの `place_id`。今の `place_id` と違えば、画面に出さずに取り直す |
| `located_at` | 緯度経度を取った日時 |

- 版 0012 で作った。**登録済みの会場は検索し直さず、`place_id` を上書きしない。** 間違いは `place_id` を直接直す。

## 未解決・検討中

次の点は [collection-policy.md](collection-policy.md) で方針を決定済み（未実装）。

- 取得元から消えた予定の扱い（削除する／非表示フラグを付ける）。
