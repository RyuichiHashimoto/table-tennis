#!/usr/bin/env bash
# 開発用 DB の有効な参照サイトから公開用の一覧ファイルを作り、コミットしてタグを付ける。
# push はしない。内容を見直してから手動で行う。
set -euo pipefail

version="${1:?usage: make release VERSION=x.y.z}"
cd "$(dirname "$0")/.."

list_file="jobs/schedule/approved_sources.json"
release_branch="main"
remote="origin"

fail() {
  echo "$1" >&2
  exit 1
}

[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "VERSION は x.y.z の形式で指定してください: ${version}"

if git rev-parse --verify --quiet "refs/tags/${version}" >/dev/null; then
  fail "git タグ '${version}' はすでにあります。別のバージョンを指定してください。"
fi
# 手元に取り込んでいないタグとの重複も防ぐ
if remote_tag="$(GIT_TERMINAL_PROMPT=0 git ls-remote --tags "$remote" "refs/tags/${version}")"; then
  [ -z "$remote_tag" ] || fail "git タグ '${version}' はすでに ${remote} にあります。別のバージョンを指定してください。"
else
  echo "警告: ${remote} に接続できないため、手元のタグだけを確認しました。" >&2
fi

[ "$(git branch --show-current)" = "$release_branch" ] || fail "${release_branch} ブランチで実行してください。"
changes="$(git status --porcelain)"
[ -z "$changes" ] || fail "コミットしていない変更があります。先にコミットするか、取り除いてください。
${changes}"

new_list="$(mktemp)"
restore_list=false
cleanup() {
  rm -f "$new_list"
  if [ "$restore_list" = true ]; then
    git restore --staged --worktree -- "$list_file"
  fi
}
trap cleanup EXIT

# 有効なサイトが無いときや DB を読めないときは、ここで止まる
docker compose exec -T table-tennis-backend uv run python -m jobs.schedule.export_sources >"$new_list" </dev/null \
  || fail "参照サイトを書き出せませんでした。開発用のコンテナが動いているか確認してください。"

restore_list=true
cat "$new_list" >"$list_file"

if git diff --quiet -- "$list_file"; then
  echo "収集元の一覧に変更はありません。"
  changed=false
else
  echo "収集元の一覧が次のように変わります。"
  git --no-pager diff -- "$list_file"
  changed=true
fi

answer=""
read -r -p "この内容で ${version} をリリースしますか？ [y/N] " answer || true
[ "$answer" = "y" ] || fail "中止しました。コミットもタグ付けもしていません。"

if [ "$changed" = true ]; then
  git commit --quiet -m "公開用の収集元の一覧を更新する（${version}）" -- "$list_file"
fi
restore_list=false
git tag "$version"

echo "タグ ${version} を付けました。公開するには次を実行してください。"
echo "  git push ${remote} ${release_branch} ${version}"
