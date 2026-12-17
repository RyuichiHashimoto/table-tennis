# 大会日程の収集ジョブ

収集元の Web ページから大会の日程を集め、PostgreSQL の `scheduled_matches` に保存するジョブ。
方針は [collection-policy.md](../../documents/features/schedule/collection-policy.md)、テーブルは [db.md](../../documents/features/schedule/db.md) を参照。

## 処理の内容（現在の実装）

`SCHEDULE_SOURCE_URLS` の URL を 1 件ずつ処理する。

1. ページを取得する（HTML・PDF・JSON）。
2. JSON はそのまま読む。HTML と PDF は本文をテキストにして、OpenAI（既定は `gpt-6-luna`）で大会を抽出する。
3. 次の大会は保存しない: 中止・延期、開催日が 1 日以上前または 550 日以上先、確信度が 0.65 未満。
4. 残りを `scheduled_matches` に upsert する。

PostgreSQL のロックで重複実行を防ぐ。別のジョブが動いている間に起動すると、エラーで終わる。

## 必要な設定

backend コンテナに渡す環境変数（開発は `.env`、公開用 PC は `.env.prod`）。

| 変数 | 必須 | 内容 |
|---|---|---|
| `SCHEDULE_SOURCE_URLS` | ○ | 収集元の URL。カンマまたは改行で区切る |
| `OPENAI_API_KEY` | HTML・PDF の収集元があるとき | OpenAI の API キー。クレジットが残っている必要がある |
| `OPENAI_MODEL` | | 抽出に使うモデル。省略すると `gpt-6-luna`。**試合動画の解析と共有の変数**なので、設定すると動画解析のモデルも変わる |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | ○ | DB の接続情報（backend と同じ） |

`.env` にある `SCHEDULE_IMPORT_MODE`・`SCHEDULE_SEARCH_PROMPT`・`SCHEDULE_ALLOWED_DOMAINS`・`SCHEDULE_AGENT_MODEL` は、このジョブでは使わない。

## 開発環境で実行する

リポジトリのルートで実行する。`jobs/` は backend コンテナの `/app/jobs` に読み取り専用でマウントされている。

```bash
# backend と DB を起動する（起動済みなら不要）
make up-backend-container

# ジョブを実行する
docker compose exec table-tennis-backend uv run python -m jobs.schedule.job
```

`.env` を書き換えたときは、コンテナを作り直してから実行する（`make restart-backend-container`）。`exec` では `.env` が読み直されない。

## 公開用 PC で実行する

公開用の構成（`docker-compose.prod.yaml`、`make prod-deploy`）は `release/*` ブランチにある。公開用 PC のリポジトリのルートで実行する。

```bash
APP_VERSION=unused docker compose --env-file .env.prod -f docker-compose.prod.yaml \
  exec -T table-tennis-backend python -m jobs.schedule.job
```

- 公開用のイメージには、ビルドした時点の `jobs/` が入っている。ジョブを変更したら、`make prod-deploy VERSION=x.y.z` でイメージを作り直すまで反映されない。
- `.env.prod` の `OPENAI_API_KEY` がコメントアウトされていると、HTML・PDF の収集元はすべてエラーになる。
- 定期実行（systemd timer で毎週金曜 20:00）はまだ設定していない。

## 結果の見方

標準出力に、収集元ごとの結果を JSON で出す。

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
| `skipped` | 条件（3. の項目）で保存しなかった数 |
| `error` | 取得や抽出のエラー。成功なら `null` |

終了コードは、すべての収集元が成功したら `0`、1 件でもエラーがあれば `1`。

## 今の実装の制限

収集方針で決めた次の点は、まだ実装していない（[collection-policy.md](../../documents/features/schedule/collection-policy.md) の ①〜④）。

- robots.txt を確認していない。同じホストへのアクセス間隔も空けていない。
- 一覧ページのリンク先（要項 PDF など）を辿らない。指定した URL の本文だけを読む。
- 日本語のファイル名を含む URL は取得できない（`UnicodeEncodeError`）。
- 表形式の PDF は、テキストにすると列が崩れ、大会名と日付の対応が取れないことがある。
- 本文が前回と同じでも、毎回 LLM を呼ぶ。
