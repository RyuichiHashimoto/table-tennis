#!/bin/bash
# Synology NAS で動かす。公開サーバからバックアップを取りに行く。
# DSM のタスクスケジューラに毎日のタスクとして登録する（手順: documents/operations/backup.md）。
# 失敗や、バックアップが止まっていることを検知すると 0 以外で終了し、DSM がメールで知らせる。
set -euo pipefail

SRC="${SRC:?例: SRC=user@192.168.1.10:./}"
DEST="${DEST:?例: DEST=/volume1/table-tennis-backup}"
SSH_KEY="${SSH_KEY:?例: SSH_KEY=/var/services/homes/ttbackup/.ssh/id_ed25519}"
KEEP="${KEEP:-30}"
PATTERN='20[0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]'

[ -d "$DEST" ] || { echo "保存先がありません: $DEST" >&2; exit 1; }

# --delete は付けない: サーバ側で消えても NAS には残す
rsync -rt --ignore-existing -e "ssh -i $SSH_KEY -o BatchMode=yes" \
  --include="/$PATTERN/" --include="/$PATTERN/*" --exclude='*' "$SRC" "$DEST/"

list() { find "$DEST" -mindepth 1 -maxdepth 1 -type d -name "$PATTERN" | sort -r; }

latest="$(list | sed -n 1p)"
[ -n "$latest" ] || { echo "バックアップが1件もありません。" >&2; exit 1; }
(cd "$latest" && sha256sum -c SHA256SUMS)
if [ -n "$(find "$latest/SHA256SUMS" -mtime +1)" ]; then
  echo "最新のバックアップが2日以上前のものです。公開サーバを確認してください: $latest" >&2
  exit 1
fi

list | tail -n "+$((KEEP + 1))" | while IFS= read -r old; do rm -rf -- "$old"; done
echo "取得完了: $latest"
