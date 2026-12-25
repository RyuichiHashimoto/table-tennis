#!/usr/bin/env bash
# 公開用のデータをバックアップする（サイトは止めない）。公開サーバで毎日実行する。
#   <BACKUP_DIR>/<日時>/postgres.dump   PostgreSQL（動画の管理情報も含む）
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

(cd "$tmp" && sha256sum postgres.dump > SHA256SUMS)
mv "$tmp" "$backup_dir/$name"
echo "バックアップ完了: $backup_dir/$name"

# 成功したときだけ、新しい順に $keep 件を残して古いものを消す
find "$backup_dir" -mindepth 1 -maxdepth 1 -type d -name '20[0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]' \
  | sort -r | tail -n "+$((keep + 1))" | while IFS= read -r old; do rm -rf -- "$old"; done
