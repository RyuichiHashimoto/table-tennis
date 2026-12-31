# DB のスキーマ変更（Alembic）

PostgreSQL のテーブルの作成と変更は Alembic で管理する。
変更は「版」（`backend/src/table_tennis_backend/migrations/versions/` の番号付きのファイル）として git に残し、
DB には適用済みの版を `alembic_version` テーブルに記録する。

## 起動時の自動適用

backend は起動の前に `python -m table_tennis_backend.common.migrate` を実行し、DB を最新の版まで進める。
開発用（`docker-compose.yaml` の `command`）と公開用（`backend/Dockerfile` の `CMD`）の両方で行う。
**適用に失敗したら backend は起動しない。**

| DB の状態 | 起動時の処理 |
|---|---|
| 版の記録がある | 未適用の版だけを実行する |
| 空（新しい DB） | 0001 から全部実行して、テーブルを作る |
| 記録が無く、テーブルはある（Alembic 導入前の DB） | 0001 のテーブルとカラムが**すべてそろっているか**を確かめ、そろっていれば「0001 は適用済み」と記録してから残りを実行する。そろっていなければ、足りないものをログに出して止まる（DB は変更しない） |

「そろっている」の判定では、型・制約・索引・コメントの違いと、余分なテーブル・カラムは問わない。
開発用 DB は `postgres/scripts/` の SQL で作られた経緯があり、`id` が bigint であるなど、モデルと細部が違うため。

## 版の一覧

| 版 | 内容 |
|---|---|
| 0001 | 0.2.0 時点のスキーマ（`matches`・`points`・`input_state`・`point_move_history`・`tag_definitions`・`scheduled_matches`） |
| 0002 | `schedule_source_pages`（大会日程の本文ハッシュと抽出結果）。すでにあれば作らない |
| 0003 | `downloaded_videos`（ダウンロード済み動画。動画用 SQLite の `tt_analyzer.db` から移した） |
| 0004 | `schedule_sources`（大会日程の参照サイト）。初期値として、2026-12 時点の収集元 6 件を登録する |
| 0005 | `scheduled_matches.entry_deadline`（申込締切日） |
| 0006 | `scheduled_matches.hidden`（日程の非表示） |
| 0007 | `schedule_fetch_requests`（画面からのデータ読み込みの受付履歴） |
| 0008 | `scheduled_matches.prefecture`（収集元に書かれた都道府県）と `schedule_venues`（調べた会場の所在地） |
| 0009 | `video_playlists`（動画ページに並べる YouTube の再生リスト） |
| 0010 | `video_playlists.videos`（再生リストに入っている動画の一覧） |
| 0011 | `scheduled_matches` の `event_types`・`team_format`・`team_size`・`gender_rule`（種目と参加の条件） |
| 0012 | `venue_places`（会場の Google の場所の番号と緯度経度） |

## 新しい版を作る

1. モデル（`match/models.py`・`schedule/store.py`・`video/store.py`・`video/playlist_store.py`）を直す。
2. **空の DB に今までの版をすべて適用したもの**と比べて、版のファイルを自動生成する。
   開発用 DB と比べると、上の細部の違いが関係のない差分として出てしまう。

   ```bash
   # 例: 使い捨ての DB を用意し、backend/ で実行する（接続先は POSTGRES_* と DB_HOST で指定する）
   alembic upgrade head
   alembic revision --autogenerate -m add_xxx --rev-id 0004
   ```

3. 生成されたファイルを**人が読んで**直す（不要な差分を消す、データの移し替えを書くなど）。番号は 0004, 0005… と続ける。
4. 同じ使い捨ての DB で `alembic upgrade head` と `alembic check`（モデルとの差分が無いことの確認）を実行する。
5. commit する。backend を起動し直せば、開発用 DB にも適用される。

テーブルを `create_all` や `ALTER TABLE` で直接作り変えない。`postgres/scripts/` の SQL（`DROP TABLE` してから作り直すもの）も、今は使わない。

## 公開用 PC への初回の適用（Alembic と動画の記録の移行）

1. **バックアップを取る**（[backup.md](backup.md)）。

   ```bash
   ./scripts/backup-prod.sh
   ```

2. いつもどおりデプロイする。起動時に「0001 を適用済みとして記録」→ 0002・0003 の適用が行われる。

   ```bash
   make prod-deploy VERSION=x.y.z
   make prod-logs   # 「DB の版の適用が完了しました」を確認する
   ```

   「0001 のテーブルまたはカラムが足りません」で止まった場合は、backend が起動していない。ログに出た足りないものを確認して相談する。
   DB は変更されていないので、前のバージョンで `make prod-deploy VERSION=<前のタグ>` すれば元に戻る。

3. 動画用 SQLite（`/app/data/tt_analyzer.db`）の記録を PostgreSQL へ写す。何度実行しても重複しない。

   ```bash
   APP_VERSION=unused docker compose --env-file .env.prod -f docker-compose.prod.yaml \
     exec -T table-tennis-backend python -m table_tennis_backend.video.import_sqlite /app/data/tt_analyzer.db
   ```

   `SQLite の記録 N 件のうち、N 件を追加しました` と出れば完了。ファイルが無い（動画を使ったことが無い）ときはエラーになるが、写すものが無いだけなので問題ない。

4. 動画解析が問題なく動くことを確かめたら、`tt_analyzer.db` は不要になる。消すまでは、そのまま残しておいてよい（もう読み書きされない）。

## 古いバックアップからの復元

`scripts/restore-prod.sh` は、`tt_analyzer.db` を含む古いバックアップ（Alembic 導入前のもの）も扱える。
PostgreSQL を復元したあと、`tt_analyzer.db` の記録を PostgreSQL へ写す。
