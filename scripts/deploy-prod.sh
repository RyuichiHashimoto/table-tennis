#!/usr/bin/env bash
# 指定した git タグの内容だけを使って公開用イメージをビルドし、起動する。
# 作業ツリーの未コミットの変更は含まれない。
set -euo pipefail

version="${1:?usage: scripts/deploy-prod.sh <git tag>}"
cd "$(dirname "$0")/.."

if ! git rev-parse --verify --quiet "refs/tags/${version}" >/dev/null; then
  echo "git タグ '${version}' がありません。" >&2
  exit 1
fi
if [ ! -f .env.prod ]; then
  echo ".env.prod がありません。.env.prod.example をコピーして作成してください。" >&2
  exit 1
fi

src="$(mktemp -d)"
trap 'rm -rf "$src"' EXIT
git archive "refs/tags/${version}" backend frontend jobs | tar -x -C "$src"

export APP_VERSION="$version" APP_SRC="$src"
compose=(docker compose --env-file .env.prod -f docker-compose.prod.yaml)
"${compose[@]}" build
"${compose[@]}" up -d --no-build
"${compose[@]}" ps
