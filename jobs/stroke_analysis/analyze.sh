#!/usr/bin/env bash
# 試合1本の分析を、質問に答えながら進める。実際の処理は stroke コマンドが行う。
# 使い方: ./analyze.sh data/作業フォルダ
set -uo pipefail

if [[ $# -ne 1 || $1 == -* ]]; then
  echo "使い方: ./analyze.sh data/作業フォルダ   （例: ./analyze.sh data/match1）" >&2
  exit 1
fi
work=$(realpath -m -- "$1")
# 入力の動画の場所は、実行したフォルダを基準にする
origin=$PWD
cd -- "$(dirname -- "${BASH_SOURCE[0]}")" || exit 1
command -v uv >/dev/null || { echo "uv が見つかりません。README.md のインストールの手順を実行してください" >&2; exit 1; }
unset VIRTUAL_ENV # 別のプロジェクトの環境が有効でも、このフォルダの環境を使う

stroke() { uv run --quiet stroke "$@"; }

# 入力を変数に入れる。入力が終わっていたら（Ctrl+D）スクリプトを終える
ask() {
  local -n answer=$2
  read -r -e -p "$1" answer || { echo; echo "中断しました。同じコマンドで続きから始められます"; exit 0; }
}

set_ranges() {
  local video line side times ranges=()
  ask "動画のファイル: " video
  video=${video#[\'\"]} video=${video%[\'\"]}
  video=${video/#\~/$HOME}
  [[ $video == /* ]] || video=$origin/$video
  [[ -f $video ]] || { echo "動画がありません: $video"; return 1; }
  echo "ゲームごとに、選手がいる側（near: 手前、far: 奥）と時間を入力してください。例: near 0:30-4:30"
  echo "終わったら、何も入力せずに Enter を押してください"
  while ask "ゲーム$((${#ranges[@]} / 2 + 1)): " line && [[ -n $line ]]; do
    read -r side times <<<"${line/=/ }"
    ranges+=(--range "$side=${times// /}")
  done
  [[ ${#ranges[@]} -gt 0 ]] || { echo "時間が入力されていません"; return 1; }
  echo "骨格を推定します。範囲の長さと同じくらいの時間がかかります（途中で止めても続きから再開できます）"
  stroke start "$video" "$work" "${ranges[@]}"
}

pick_players() {
  local line pick hand options=()
  if [[ ! -f $work/choices.json ]]; then
    ask "利き手（right: 右、left: 左）: " hand
    options+=(--hand "$hand")
  fi
  echo "画像を開き、選手の番号を「時刻:番号」で入力してください。空白で区切って、いくつでも書けます"
  echo "例: 0:08:5 5:36:4   （写っていなければ番号を 0 にする）"
  ask "選手: " line
  for pick in $line; do options+=(--pick "$pick"); done
  [[ -n $line ]] || { echo "変更しませんでした"; return 0; }
  stroke track "$work" "${options[@]}"
}

choose_scenes() {
  local include exclude options=()
  echo "$work/pages/ の一覧画像を見て、番号を入力してください（例: 1,2,8-10）。無ければ Enter"
  ask "追加するフォアハンド: " include
  ask "外すフォアハンド: " exclude
  [[ -n $include ]] && options+=(--include "$include")
  [[ -n $exclude ]] && options+=(--exclude "$exclude")
  [[ ${#options[@]} -gt 0 ]] || { echo "変更しませんでした"; return 0; }
  stroke finish "$work" "${options[@]}"
}

fix_hits() {
  local line hit options=()
  echo "打った瞬間を「番号:時刻」で入力してください。時刻は、スロー動画の左上に出ている秒数です"
  echo "例: 28:341.74 32:365.18"
  ask "打点: " line
  for hit in $line; do options+=(--hit "$hit"); done
  [[ ${#options[@]} -gt 0 ]] || { echo "変更しませんでした"; return 0; }
  stroke finish "$work" "${options[@]}"
}

# まだ済んでいない工程を、順に進める
[[ -f $work/ranges.json && -f $work/detections.npz ]] || until set_ranges; do echo "もう一度入力してください"; done
if [[ ! -f $work/candidates.csv ]]; then
  echo "選手を選ぶ画像: $work/"
  find "$work" -maxdepth 1 -name 'players_*.jpg' -printf '  %f\n' | sort -V
fi
until [[ -f $work/candidates.csv ]]; do pick_players; done

while true; do
  cat <<MENU

作業フォルダ: $work
  1) 選手の指定を追加・修正する
  2) フォアハンドを追加する・外す
  3) 打った瞬間を直す
  4) ゲームの時間や立ち位置を変える
  5) 集計とスロー動画を作り直す（candidates.csv を直接編集したとき）
  q) 終わる
MENU
  ask "番号: " choice
  case $choice in
    1) pick_players ;;
    2) choose_scenes ;;
    3) fix_hits ;;
    4) set_ranges && stroke track "$work" ;;
    5) stroke finish "$work" ;;
    q | Q) break ;;
    *) echo "1〜5 か q を入力してください" ;;
  esac
done
