# 公開用のデプロイ

開発用 PC で git タグを付け、公開サーバでそのタグを指定してビルド・起動する。

| 場所 | 行うこと | コマンド |
|---|---|---|
| 開発用 PC | 収集元の一覧の更新、タグ付け、push | `make release VERSION=x.y.z` → `git push` |
| 公開サーバ | タグの内容でビルドして起動 | `make prod-deploy VERSION=x.y.z` |

公開サーバで動くのは `docker-compose.prod.yaml` の 4 つのコンテナ（frontend・backend・DB・`cloudflared`）。
ホストのポートは公開せず、外部からは Cloudflare Tunnel 経由でのみ届く。

以下の `<...>` と `x.y.z`（新しい版の番号）は読み替える。

- 初めてのサーバ: 「[初回の準備](#初回の準備)」から始める。
- 2 回目以降の更新: 次の「[2 回目以降の更新](#2-回目以降の更新通しの手順)」を上から順に実行する。

## 2 回目以降の更新（通しの手順）

各手順の説明と注意点は、後の 1〜3 章にある。

### 開発用 PC

```bash
# 1. 作業ブランチの変更をコミットして push する
git status
git add <変更したファイル>
git commit -m "<変更の内容>"
git push -u origin <作業ブランチ>

# 2. main に取り込んで push する
git switch main
git pull --ff-only origin main
git merge --no-ff <作業ブランチ>
git push origin main

# 3. 最新のタグを確かめ、次の番号でリリースする（差分を見て y と答える）
make up-app-container
git fetch --tags origin
git tag --sort=-v:refname | head -n 1
make release VERSION=x.y.z

# 4. リリースのコミットとタグを push する
git push origin main x.y.z
```

push は 2 回必要。手順 2 は変更そのもの、手順 4 は `make release` が作ったコミットとタグを送る。
手順 4 を忘れると、公開サーバで「git タグがありません」となる。
GitHub のプルリクエストでマージするときは、手順 2 の `git merge` と `git push` の代わりに、マージ後に `git pull` する。

### 公開サーバ

```bash
# 5. 今の版を控える（IMAGE の列のタグ）
cd <リポジトリのパス>
make prod-ps

# 6. リポジトリを更新する
git switch main
git pull --ff-only origin main
git fetch --tags origin

# 7. DB のスキーマと環境変数の変更を確かめる（.env.prod.example が出たら .env.prod を見直す）
git diff --stat <今の版> x.y.z -- backend/src/table_tennis_backend/migrations/versions .env.prod.example

# 8. バックアップを取ってからデプロイする
./scripts/backup-prod.sh
make prod-deploy VERSION=x.y.z

# 9. 確認する
make prod-ps
curl -fsS https://api.ytc-tt.app/health
```

最後に https://ytc-tt.app を開き、変更が反映されていることを確かめる。
問題があれば「[元に戻す](#元に戻すロールバック)」を行う。
公開用の日程と大会動画を開発用と同じ内容にしたいときだけ、続けて「[4 章](#4-日程と大会動画を開発用-db-から複製する必要なときだけ)」を行う。

## 1. リリースする（開発用 PC）

1. 公開したい変更を `main` にマージし、コミットしていない変更が無い状態にする。
2. 開発用のコンテナを起動しておく。開発用 DB の有効な参照サイトを、公開用の収集元の一覧に書き出すため。

   ```bash
   make up-app-container
   ```

3. 最新のタグを確かめ、次の番号でリリースする。

   ```bash
   git fetch --tags origin
   git tag --sort=-v:refname | head -n 1
   make release VERSION=x.y.z
   ```

   収集元の一覧（`jobs/schedule/approved_sources.json`）の差分が表示される。問題なければ `y` と答えると、
   一覧のコミット（変更があるときだけ）とタグ付けが行われる。`y` 以外なら何も残らない。

4. 内容を見直して push する。`make release` は push しない。

   ```bash
   git push origin main x.y.z
   ```

## 2. デプロイする（公開サーバ）

リポジトリのルートで実行する。

1. 今の版を控える（`IMAGE` の列のタグ）。元に戻すときに使う。

   ```bash
   make prod-ps
   ```

2. リポジトリを更新する。

   ```bash
   git switch main
   git pull --ff-only origin main
   git fetch --tags origin
   ```

   イメージの中身（`backend/`・`frontend/`・`jobs/`）はタグから取り出されるが、
   `docker-compose.prod.yaml` と `scripts/` は**手元のファイルがそのまま使われる**ので、`git pull` も必要。

3. DB のスキーマ変更と、環境変数の見本の変更があるかを確かめる。

   ```bash
   git diff --stat <今の版> x.y.z -- backend/src/table_tennis_backend/migrations/versions .env.prod.example
   ```

   - `migrations/versions` に変更がある: 起動時に自動で適用される（[db-migration.md](db-migration.md)）。**次のバックアップを必ず取る。**
   - `.env.prod.example` に変更がある: 必要な項目を `.env.prod` に足す。

4. バックアップを取る（[backup.md](backup.md)）。

   ```bash
   ./scripts/backup-prod.sh
   ```

5. デプロイする。ビルドが終わってからコンテナを入れ替えるので、サイトが止まるのは入れ替えの間だけ。

   ```bash
   make prod-deploy VERSION=x.y.z
   ```

## 3. 確認する

```bash
make prod-ps      # 4 つとも起動中で、backend と DB が healthy、版が x.y.z
make prod-logs    # 「DB の版の適用が完了しました」が出ている（Ctrl+C で抜ける）
curl -fsS https://api.ytc-tt.app/health
```

最後に https://ytc-tt.app を開き、日程などのデータが表示されることと、今回の変更が反映されていることを確かめる。

収集元や収集の処理を変えた版で、定期実行を待たずに日程へ反映したいときは、次を実行する。

```bash
make prod-run-schedule-job
```

## 4. 日程と大会動画を開発用 DB から複製する（必要なときだけ）

公開用の日程・参照サイト・大会動画の**中身を捨て**、開発用 DB の内容に入れ替える。
公開用だけで登録した再生リストや、日程を非表示にした設定も消える。試合の記録・タグ・ダウンロードした動画の情報は変わらない。

先に 1〜3 章を済ませ、開発用と公開用を同じ版にしておく。公開用は起動時に参照サイトを
`approved_sources.json` に合わせるので、リリースに含まれていない参照サイトは、複製しても無効になり、その大会も表示されない。

1. 開発用 PC で書き出し、公開サーバへ送る。同じ名前のファイルがあると止まるので、前回のものは消しておく。

   ```bash
   scripts/copy-schedule.sh export /tmp/copy.dump
   scp /tmp/copy.dump <ユーザー>@<公開サーバ>:/tmp/copy.dump
   ```

2. 公開サーバのリポジトリのルートで取り込む。確認に `yes` と答えると、公開用 DB 全体をバックアップし、
   backend を止めて入れ替え、再開する。その間はサイトのデータを表示できない。

   ```bash
   scripts/copy-schedule.sh import /tmp/copy.dump
   ```

3. 「入れ替えが完了しました。」と出たら、日程と大会動画の画面を開発用と見比べる。問題なければ、両方の `/tmp/copy.dump` を消す。

「入れ替えに失敗しました」と出たときは、公開用のデータは元のまま残っている。多くは開発用と公開用の版の違いなので、版をそろえてやり直す。

入れ替えた後で元に戻すときは、直前のバックアップを復元する。**試合の記録なども含めて DB 全体がその時点に戻る。**

```bash
./scripts/restore-prod.sh backups/before-restore/<日時>
```

## 元に戻す（ロールバック）

### DB のスキーマ変更をまたがない場合

前の版を指定してデプロイする。

```bash
make prod-deploy VERSION=<前の版>
```

### DB のスキーマ変更をまたぐ場合

新しい版が適用された DB では、それを知らない古い backend は起動できない。DB もデプロイ前のバックアップに戻す。
**バックアップより後に登録されたデータは失われる**ので、急がないなら、直した新しい版を出すほうがよい。

1. 前の版をデプロイする。backend が起動できずエラーで終わるが、そのまま進める。
   先に復元すると、新しい backend が起動してスキーマ変更をもう一度適用してしまう。

   ```bash
   make prod-deploy VERSION=<前の版>
   ```

2. デプロイ前のバックアップを復元し、もう一度デプロイする。

   ```bash
   ./scripts/restore-prod.sh backups/<日時>
   make prod-deploy VERSION=<前の版>
   ```

新しい版で増えたテーブルは、復元しても消えずに残る。その後に新しい版をデプロイすると、
「すでにある」というエラーでスキーマ変更に失敗することがある。その場合はログに出たテーブルを確認して対処する。

## うまくいかないとき

| 症状 | 原因と対処 |
|---|---|
| `git タグ 'x.y.z' がありません` | 開発用 PC で push したかを確かめ、公開サーバで `git fetch --tags origin` を実行する |
| `.env.prod がありません` | 「初回の準備」の手順 2 を行う |
| ビルドが失敗する | 動いているコンテナは前の版のまま。エラーを直し、新しい番号でリリースし直す |
| backend が起動しない・再起動を繰り返す | `make prod-logs` を見る。`DB の版の適用に失敗しました` なら [db-migration.md](db-migration.md) を参照。`Can't locate revision` なら DB が backend より新しい（「元に戻す」を参照） |
| backend は healthy なのに外から開けない | `cloudflared` のログと、Cloudflare のダッシュボードの Tunnel の状態、`TUNNEL_TOKEN` を確かめる |
| 画面は開くがデータが出ない | `.env.prod` の `FRONTEND_API_BASE` と `CORS_ALLOW_ORIGINS` が、実際の URL と合っているか確かめる |

`.env.prod` を書き換えただけのときも、今の版で `make prod-deploy VERSION=<今の版>` を実行すれば反映される。
ただし `POSTGRES_PASSWORD` は DB の初回起動時に確定するので、後からここだけ変えると接続できなくなる。

サイトを止めるときは `make prod-down`。データは Docker のボリュームに残る。
**`docker compose down` に `-v` を付けると DB も消えるので、付けない。**

## 初回の準備

公開サーバに git・make・Docker（Compose と Buildx を含む）を入れておく。

1. リポジトリを取得する。

   ```bash
   git clone https://github.com/RyuichiHashimoto/table-tennis.git
   cd table-tennis
   ```

2. `.env.prod` を作り、空欄を埋める。

   ```bash
   cp .env.prod.example .env.prod
   chmod 600 .env.prod
   ```

   | 項目 | 内容 |
   |---|---|
   | `POSTGRES_PASSWORD` | DB のパスワード。初回起動の前に決める |
   | `TUNNEL_TOKEN` | Cloudflare のダッシュボードで作った Tunnel のトークン |
   | `FRONTEND_API_BASE`・`CORS_ALLOW_ORIGINS` | API の URL と画面の URL。見本と違うドメインを使うときだけ変える |
   | `OPENAI_API_KEY` | LLM を使う日程の収集と動画分析に必要。使うなら行頭の `#` を外して書く |
   | `GOOGLE_PLACES_API_KEY` | 会場の位置を調べるのに必要（Places API (New) だけに制限したキー）。使うなら行頭の `#` を外して書く |
   | `GOOGLE_MAPS_BROWSER_KEY` | 日程の地図の表示に必要。画面に出るキーなので、Maps JavaScript API と画面の URL だけに制限する。無ければ「地図」のボタンを出さない |

   **Google のキーを使い始める前に、1 日の上限を設定する。** 無料枠を超えて請求されるのを防ぐため。
   Google Cloud の「Google Maps Platform」→「割り当て」で、次の「1 日あたり」の値を変える。
   上限に達した API は、その日は止まる（太平洋時間の 0 時に戻る）。地図が止まっても、リスト表示は使える。

   | API | 数えるもの | 1 日の上限 | 無料枠（月。2026-12 時点） |
   |---|---|---|---|
   | Maps JavaScript API | 地図の読み込み | 300 | 10,000 |
   | Places API (New) | 会場名の検索（Text Search） | 100 | 5,000 |
   | Places API (New) | 場所の詳細（Place Details） | 100 | 10,000 |

   無料枠は変わることがある。上限は「無料枠 ÷ 31」以下にする（[Google の説明](https://developers.google.com/maps/billing-and-pricing/manage-costs)）。
   予算アラートは知らせるだけで、課金は止まらない。

   **Google Cloud の無料トライアル中は、上限を設定できない（2026-12 時点）。** [トライアル中は請求されない](https://docs.cloud.google.com/free/docs/free-cloud-features)ので、そのまま使ってよい。
   90 日たつか 300 ドル分を使い切ると、地図と会場の検索が止まる。続けるときは、終わる前に次の順で切り替える。

   1. 「割り当て」の「Map loads per day」で、地図が 1 日に何回開かれたかを確かめ、続けるか決める。
   2. 有料アカウントに切り替え、すぐに上の表の上限を設定する。
   3. 上限を設定できなければ、地図表示用のキーを無効にする（地図だけが止まり、リスト表示は使える）。

   `.env.prod` は git にもバックアップにも含まれないので、パスワード管理ソフトなどに控えておく。

3. Cloudflare のダッシュボードで、Tunnel の転送先を設定する。この設定はリポジトリには無い。

   | 公開する URL | 転送先 |
   |---|---|
   | `https://ytc-tt.app` | `http://table-tennis-frontend:4200` |
   | `https://api.ytc-tt.app` | `http://table-tennis-backend:8000` |

4. 「[2. デプロイする](#2-デプロイする公開サーバ)」の手順 5 と「[3. 確認する](#3-確認する)」を行う。DB のテーブルは起動時に作られる。
5. 前のサーバから移すときは、データを復元する（[backup.md](backup.md)）。
6. 毎日のバックアップ（[backup.md](backup.md)）と、週 1 回の日程の収集
   （[jobs/schedule/README.md](../../jobs/schedule/README.md#週-1-回自動で実行するcron)）を cron に登録する。
