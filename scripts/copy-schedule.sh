#!/usr/bin/env bash
# 開発用 DB の日程と大会動画を、公開用 DB へそのまま複製する。公開用にあった同じテーブルの中身は捨てる。
# 試合の記録・タグ・ダウンロードした動画の情報は変えない。
#   開発用 PC:   scripts/copy-schedule.sh export <書き出すファイル>
#   公開サーバ:  scripts/copy-schedule.sh import <書き出したファイル>
# 公開用は起動時に参照サイトを approved_sources.json に合わせ、一覧に無いサイトを無効にする。
# 先に make release と make prod-deploy を済ませ、開発用と同じ版にしておくこと。
set -euo pipefail
umask 077

tables=(
  schedule_fetch_requests
  schedule_source_pages
  schedule_sources
  schedule_venues
  scheduled_matches
  video_playlists
)

usage() {
  echo "usage: scripts/copy-schedule.sh export|import <ファイル>" >&2
  exit 1
}

[ $# -eq 2 ] || usage
mode="$1"
file="$(realpath -m -- "$2")"
cd "$(dirname "$0")/.."

export_dev() {
  [ ! -e "$file" ] || { echo "$file はすでにあります。別の名前を指定してください。" >&2; exit 1; }
  # 途中で失敗したファイルを使わないよう、完成してから正式な名前に変える
  tmp="$(mktemp "$file.partial-XXXXXX")"
  trap 'rm -f "$tmp"' EXIT
  docker compose exec -T table-tennis-db \
    sh -c 'pg_dump -Fc -a "$@" -U "$POSTGRES_USER" "$POSTGRES_DB"' sh "${tables[@]/#/--table=public.}" \
    < /dev/null > "$tmp"
  mv "$tmp" "$file"
  echo "書き出し完了: $file"
}

import_prod() {
  [ -f "$file" ] || { echo "$file がありません。" >&2; exit 1; }
  # APP_VERSION は compose の必須変数だが、ここでは使われない
  export APP_VERSION=unused
  compose=(docker compose --env-file .env.prod -f docker-compose.prod.yaml)

  # バックアップなど別のファイルを渡したときに、関係の無いテーブルを変えない
  list="$("${compose[@]}" exec -T table-tennis-db pg_restore --list < "$file")"
  found="$(awk '$4 == "TABLE" && $5 == "DATA" { print $7 }' <<< "$list" | sort)"
  if [ "$found" != "$(printf '%s\n' "${tables[@]}" | sort)" ]; then
    echo "$file は、このスクリプトの export で書き出したファイルではありません。" >&2
    exit 1
  fi

  echo "公開用の次のテーブルの中身を捨て、$file の内容に入れ替えます。"
  printf '  %s\n' "${tables[@]}"
  read -r -p "続けるには yes と入力: " answer
  [ "$answer" = yes ] || { echo "中止しました。"; exit 1; }

  # 間違えたときに戻せるよう、今の状態を残す（古いバックアップの削除は起こさない）
  BACKUP_DIR="$PWD/backups/before-restore" BACKUP_KEEP=1000 ./scripts/backup-prod.sh

  # 入れ替え中に書き込まれないよう止める。失敗しても、動いていたなら必ず再開する
  if "${compose[@]}" ps --services --status running | grep -qx table-tennis-backend; then
    trap '"${compose[@]}" start table-tennis-backend' EXIT
    "${compose[@]}" stop table-tennis-backend
  fi

  # ファイルを最後まで読めたときだけ、1 つのトランザクションで入れ替える
  truncate_sql="TRUNCATE $(IFS=,; echo "${tables[*]/#/public.}")"
  if ! "${compose[@]}" exec -T table-tennis-db sh -c '
    sql="$(mktemp)" && trap "rm -f \"$sql\"" EXIT &&
    pg_restore -a --no-owner -f "$sql" &&
    psql -X -1 -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1" -f "$sql" > /dev/null
  ' sh "$truncate_sql" < "$file"; then
    echo "入れ替えに失敗しました。DB は変更されていません。開発用と公開用の版が同じか確認してください。" >&2
    exit 1
  fi
  echo "入れ替えが完了しました。"
}

case "$mode" in
  export) export_dev ;;
  import) import_prod ;;
  *) usage ;;
esac
