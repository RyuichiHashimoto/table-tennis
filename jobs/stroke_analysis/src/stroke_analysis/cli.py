"""コマンドラインの入口。工程ごとのサブコマンドから api.py の関数を呼ぶ。"""

from __future__ import annotations

import argparse
from dataclasses import replace
import math
import sys
import time

from stroke_analysis import api
from stroke_analysis.common.backends import BACKEND_NAMES, DEFAULT_BACKEND
from stroke_analysis.common.config import DETECTION_MIN_CONFIDENCE, MIN_KEYPOINT_CONFIDENCE, NOTE_2D
from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.schemas import HANDS, PlayerPick
from stroke_analysis.strokes import DEFAULT_STROKE, STROKES, get_stroke

SHORT_GAP_SEC = 1.0  # これより短い欠損は、件数だけを表示する


class Progress:
    """進み具合と残り時間の表示。画面でないとき（ログなど）は10%ごとに1行出す。"""

    def __init__(self, title: str) -> None:
        self._title = title
        self._start = time.monotonic()
        self._interactive = sys.stderr.isatty()
        self._last = -1

    def __call__(self, done: int, total: int) -> None:
        percent = 100 * done // max(total, 1)
        if percent == self._last or (not self._interactive and percent // 10 == self._last // 10):
            return
        self._last = percent
        elapsed = time.monotonic() - self._start
        remaining = elapsed * (total - done) / done if done else 0
        text = f"{self._title}: {percent:3d}% ({done}/{total}) 残り約{remaining:.0f}秒"
        if self._interactive:
            print(f"\r{text}\033[K", end="\n" if done >= total else "", file=sys.stderr, flush=True)
        else:
            print(text, file=sys.stderr, flush=True)


def _pick(text: str) -> PlayerPick:
    try:
        seconds, number = text.split(":")
        return PlayerPick(float(seconds), int(number))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"「秒:番号」の形で指定してください（例: 12.0:3）: {text}") from exc


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stroke", description="卓球の動画から、打法ごとの姿勢を分析します")
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, help_text: str) -> argparse.ArgumentParser:
        return commands.add_parser(name, help=help_text, description=help_text)

    def add_stroke(command: argparse.ArgumentParser) -> None:
        command.add_argument("--stroke", choices=list(STROKES), default=DEFAULT_STROKE, help="打法")

    def add_confidence(command: argparse.ArgumentParser, default: float = MIN_KEYPOINT_CONFIDENCE) -> None:
        command.add_argument(
            "--min-confidence", type=float, default=default, help=f"使う関節の信頼度の下限（既定: {default}）"
        )

    prepare = add("prepare", "1. 動画を分析用に変換する")
    prepare.add_argument("input", help="mp4 か mov")
    prepare.add_argument("work_dir", help="結果を置く作業フォルダ（動画1本につき1つ）")
    prepare.add_argument("--fps", type=float, help="変換後のフレームレート（省略時は元の動画に合わせる）")
    prepare.add_argument("--overwrite", action="store_true", help="別の動画の作業フォルダを使い直す")

    players = add("players", "2. 人物に番号を付けた画像を作る")
    players.add_argument("work_dir")
    players.add_argument("--time", type=float, required=True, help="画像の時刻（秒）")
    players.add_argument("--backend", choices=BACKEND_NAMES, default=DEFAULT_BACKEND)

    pose = add("pose", "3. 選んだ選手の骨格を推定する")
    pose.add_argument("work_dir")
    pose.add_argument(
        "--pick", type=_pick, action="append", required=True, metavar="秒:番号", help="選手の指定（何度でも書ける）"
    )
    pose.add_argument("--backend", choices=BACKEND_NAMES, default=DEFAULT_BACKEND)

    detect = add("detect", "4. スイングの候補を探す")
    detect.add_argument("work_dir")
    detect.add_argument("--hand", choices=HANDS, required=True, help="利き手")
    add_stroke(detect)
    add_confidence(detect, DETECTION_MIN_CONFIDENCE)
    detect.add_argument("--height", type=float, help="手首の速さの下限（胴の長さ/秒）")
    detect.add_argument("--prominence", type=float, help="前後と比べたピークの高さの下限（胴の長さ/秒）")
    detect.add_argument("--distance-sec", type=float, help="候補どうしの最短の間隔（秒）")
    detect.add_argument("--smooth-window-sec", type=float, help="平滑化の窓（秒）")
    detect.add_argument("--overwrite", action="store_true", help="今の candidates.csv（ラベルを含む）を捨ててやり直す")

    metrics = add("metrics", "5. ラベルを付けた場面の指標を計算する")
    metrics.add_argument("work_dir")
    metrics.add_argument("--hand", choices=HANDS, help="利き手（省略時は detect で指定した手）")
    add_stroke(metrics)
    add_confidence(metrics)

    overlay = add("overlay", "6. 骨格付きのスロー動画を作る")
    overlay.add_argument("work_dir")
    overlay.add_argument("--speed", type=float, default=0.25, help="再生の速さ（既定: 0.25倍）")
    add_stroke(overlay)
    add_confidence(overlay)

    summary = add("summary", "7. 場面ごとの表と全体の集計を作る")
    summary.add_argument("work_dir")
    add_stroke(summary)
    return parser


def _run(args: argparse.Namespace) -> None:
    if args.command == "prepare":
        info = api.prepare_video(args.input, args.work_dir, args.fps, args.overwrite, Progress("動画の変換"))
        print(f"{info.width}x{info.height} {info.fps:.2f}fps {info.duration_sec:.1f}秒: {args.work_dir}/video.mp4")
    elif args.command == "players":
        players = api.list_players(args.work_dir, args.time, args.backend)
        print(f"{len(players)}人に番号を付けました: {args.work_dir}/players_{args.time:.3f}.jpg")
        print(f"次は、画像で選手の番号を確かめて `stroke pose {args.work_dir} --pick {args.time:g}:番号`")
    elif args.command == "pose":
        pose = api.estimate_pose(args.work_dir, args.pick, args.backend, Progress("骨格推定"))
        gaps = pose.missing_ranges()
        print(f"選手を追えたフレーム: {100 * pose.tracked.mean():.1f}%（見失った区間 {len(gaps)} か所）")
        for start, end in gaps:
            if end - start >= SHORT_GAP_SEC:
                print(f"  見失った区間: {start:.1f}〜{end:.1f}秒")
        if any(end - start >= SHORT_GAP_SEC for start, end in gaps):
            print("この区間も分析するには、区間の中の時刻で `stroke players` を実行し、--pick を追加してください")
    elif args.command == "detect":
        names = ("height", "prominence", "distance_sec", "smooth_window_sec")
        changes = {name: getattr(args, name) for name in names if getattr(args, name) is not None}
        if any(value <= 0 for value in changes.values()):
            raise StrokeAnalysisError("検出の設定には 0 より大きい値を指定してください")
        found = api.detect_swings(
            args.work_dir,
            args.hand,
            replace(get_stroke(args.stroke).swing_params, **changes),
            args.stroke,
            args.min_confidence,
            args.overwrite,
            Progress("コマ送り画像"),
        )
        label = get_stroke(args.stroke).label
        print(f"候補 {len(found)} 件: {args.work_dir}/candidates.csv、画像: {args.work_dir}/frames/")
        print(f"次は、画像を見て candidates.csv の label 欄に {label} と書いてください")
    elif args.command == "metrics":
        results = api.compute_metrics(args.work_dir, args.hand, args.min_confidence, args.stroke)
        print(f"{len(results)} 場面の指標を計算しました")
    elif args.command == "overlay":
        path = api.render_overlay(
            args.work_dir, args.speed, args.stroke, args.min_confidence, Progress("スロー動画")
        )
        print(f"スロー動画: {path}")
    elif args.command == "summary":
        summary = api.summarize(args.work_dir, args.stroke)
        print(f"{summary.scene_count} 場面の集計（{NOTE_2D}）")
        for row in summary.rows:
            if math.isfinite(row.median):
                numbers = f"中央値 {row.median:.2f}（四分位範囲 {row.q1:.2f}〜{row.q3:.2f}）{row.unit}"
            else:
                numbers = "計算できた場面なし"
            print(f"  {row.description}: {numbers} [{row.count}場面]")
        print(f"保存先: {args.work_dir}/{args.stroke}/")


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        _run(args)
    except StrokeAnalysisError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n中断しました", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
