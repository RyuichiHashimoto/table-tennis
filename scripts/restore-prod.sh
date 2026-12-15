#!/usr/bin/env bash
# バックアップから公開用のデータを復元する。今のデータは上書きされる。
# 先に make prod-deploy で公開用コンテナを起動しておくこと。
set -euo pipefail

src="$(cd "${1:?usage: scripts/restore-prod.sh <バックアップのフォルダ>}" && pwd)"
cd "$(dirname "$0")/.."
export APP_VERSION=unused
compose=(docker compose --env-file .env.prod -f docker-compose.prod.yaml)

(cd "$src" && sha256sum -c SHA256SUMS)

echo "公開用のデータを $src の内容で上書きします。"
read -r -p "続けるには yes と入力: " answer
[ "$answer" = yes ] || { echo "中止しました。"; exit 1; }

# 間違えたときに戻せるよう、今の状態を別の場所に残す（古いバックアップの削除は起こさない）
if [ "${SKIP_SAFETY_BACKUP:-}" != 1 ]; then
  BACKUP_DIR="$PWD/backups/before-restore" BACKUP_KEEP=1000 ./scripts/backup-prod.sh || {
    echo "復元前のバックアップに失敗したため中止しました。DB が壊れている場合は SKIP_SAFETY_BACKUP=1 を付けて実行してください。" >&2
    exit 1
  }
fi

# 復元中に書き込まれないよう、動いているものだけ止めて、最後に同じものを起動する
running=()
for s in cloudflared table-tennis-backend; do
  if "${compose[@]}" ps --services --status running | grep -qx "$s"; then running+=("$s"); fi
done
[ ${#running[@]} -eq 0 ] || "${compose[@]}" stop "${running[@]}"

# 途中で失敗したら DB は元のまま残る (--single-transaction)
if ! "${compose[@]}" exec -T table-tennis-db \
  sh -c 'pg_restore --clean --if-exists --single-transaction --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < "$src/postgres.dump"; then
  echo "復元に失敗しました。DB は変更されていません。サイトは停止中です (再開: make prod-deploy VERSION=...)" >&2
  exit 1
fi
"${compose[@]}" cp "$src/tt_analyzer.db" table-tennis-backend:/app/data/tt_analyzer.db

[ ${#running[@]} -eq 0 ] || "${compose[@]}" start "${running[@]}"
echo "復元が完了しました。"
