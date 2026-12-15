#!/usr/bin/env bash
# 公開用のデータをバックアップする（サイトは止めない）。公開サーバで毎日実行する。
#   <BACKUP_DIR>/<日時>/postgres.dump   PostgreSQL
#   <BACKUP_DIR>/<日時>/tt_analyzer.db  動画の管理情報 (SQLite)
#   <BACKUP_DIR>/<日時>/SHA256SUMS      破損確認用
# 動画ファイル本体と .env.prod は含まない。
set -euo pipefail
umask 077

cd "$(dirname "$0")/.."
backup_dir="${BACKUP_DIR:-$PWD/backups}"
keep="${BACKUP_KEEP:-7}"
# APP_VERSION は compose の必須変数だが、ここでは使われない
export APP_VERSION=unused
compose=(docker compose --env-file .env.prod -f docker-compose.prod.yaml)

mkdir -p "$backup_dir"
# 誤ってコミットしないよう、フォルダごと git の対象外にする
echo '*' > "$backup_dir/.gitignore"
name="$(date +%Y%m%d-%H%M%S)"
# 書きかけを NAS に取られないよう、完成してから正式な名前に変える
tmp="$backup_dir/.partial-$name"
mkdir "$tmp"
trap 'rm -rf "$tmp"' EXIT

"${compose[@]}" exec -T table-tennis-db \
  sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$tmp/postgres.dump"
"${compose[@]}" exec -T table-tennis-db pg_restore --list < "$tmp/postgres.dump" > /dev/null

# 書き込み中でも壊れないよう、ファイルのコピーではなく SQLite のバックアップ機能を使う
"${compose[@]}" exec -T table-tennis-backend python -c '
import os, sqlite3, sys, tempfile
src = sqlite3.connect("file:" + os.environ["VIDEO_DB_PATH"] + "?mode=ro", uri=True)
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "backup.db")
    dst = sqlite3.connect(path)
    src.backup(dst)
    dst.close()
    with open(path, "rb") as f:
        sys.stdout.buffer.write(f.read())
' > "$tmp/tt_analyzer.db"

(cd "$tmp" && sha256sum postgres.dump tt_analyzer.db > SHA256SUMS)
mv "$tmp" "$backup_dir/$name"
echo "バックアップ完了: $backup_dir/$name"

# 成功したときだけ、新しい順に $keep 件を残して古いものを消す
find "$backup_dir" -mindepth 1 -maxdepth 1 -type d -name '20[0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]' \
  | sort -r | tail -n "+$((keep + 1))" | while IFS= read -r old; do rm -rf -- "$old"; done
