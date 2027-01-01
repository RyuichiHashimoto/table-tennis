"""コマンドラインの入口。工程ごとのサブコマンドから api.py の関数を呼ぶ。"""

from __future__ import annotations

import argparse
from dataclasses import replace
import math
import sys
import time

from stroke_analysis import api, workflow
from stroke_analysis.common.backends import BACKEND_NAMES, DEFAULT_BACKEND
from stroke_analysis.common.config import (
    DETECTION_MIN_CONFIDENCE,
    MIN_KEYPOINT_CONFIDENCE,
    NOTE_2D,
    OVERLAY_AFTER_SEC,
    OVERLAY_BEFORE_SEC,
)
from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.ranges import SIDES, GameRange, format_time, parse_time
from stroke_analysis.common.schemas import HANDS, HIT_BY_SPEED, PlayerPick, Summary
from stroke_analysis.strokes import DEFAULT_STROKE, STROKES, get_stroke

SHORT_GAP_SEC = 1.0  # これより短い欠損は、件数だけを表示する


class Progress:
    """進み具合と残り時間の表示。画面でないとき（ログなど）は10%ごとに1行出す。"""

    def __init__(self, title: str) -> None:
        self._title = title
        self._interactive = sys.stderr.isatty()
        self._last = 100

    def __call__(self, done: int, total: int) -> None:
        percent = 100 * done // max(total, 1)
        if self._last == 100:  # 始まり（同じ表示を次の処理でも使う）。準備の時間を含めないよう、ここから計る
            self._start, self._first, self._last = time.monotonic(), done, -1
        if percent == self._last or (not self._interactive and percent // 10 == self._last // 10):
            return
        self._last = percent
        text = f"{self._title}: {percent:3d}% ({done}/{total})"
        if done > self._first:
            elapsed = time.monotonic() - self._start
            text += f" 残り約{elapsed * (total - done) / (done - self._first):.0f}秒"
        if self._interactive:
            print(f"\r{text}\033[K", end="\n" if done >= total else "", file=sys.stderr, flush=True)
        else:
            print(text, file=sys.stderr, flush=True)


def _pick(text: str) -> PlayerPick:
    try:
        when, _, number = text.rpartition(":")
        pick = PlayerPick(parse_time(when), int(number))
        if pick.number < 0:
            raise ValueError(text)
        return pick
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"「時刻:番号」の形で指定してください（12:3 は12秒の3番、4:35:3 は4分35秒の3番）: {text}"
        ) from exc


def _range(text: str) -> GameRange:
    try:
        side, times = text.split("=")
        start, end = times.split("-")
        return GameRange(side.strip().lower(), parse_time(start), parse_time(end))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"「立ち位置=開始-終了」の形で指定してください（例: near=0:30-4:30）: {text}"
        ) from exc


def _time(text: str) -> float:
    try:
        return parse_time(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"時刻は「4:35.5」か秒で指定してください: {text}") from exc


def _hit(text: str) -> tuple[int, float]:
    try:
        number, _, when = text.partition(":")
        return int(number), parse_time(when)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"「番号:時刻」の形で指定してください（例: 28:5:41.74 か 28:341.74）: {text}"
        ) from exc


def _ids(text: str) -> list[int]:
    """「1,2,8-10」を番号の一覧にする。"""
    try:
        result: list[int] = []
        for part in text.replace("、", ",").split(","):
            if part.strip():
                first, _, last = part.partition("-")
                result.extend(range(int(first), int(last or first) + 1))
        if not result:
            raise ValueError(text)
        return result
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"番号は「1,2,8-10」の形で指定してください: {text}") from exc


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

    def add_sound(command: argparse.ArgumentParser) -> None:
        command.add_argument(
            "--no-sound", action="store_true", help="打った瞬間を打球音で決めず、手首が最も速い時刻にする"
        )

    def add_video_options(command: argparse.ArgumentParser) -> None:
        command.add_argument("--speed", type=float, default=0.25, help="スロー動画の再生の速さ（既定: 0.25倍）")
        for name, default, word in (("before", OVERLAY_BEFORE_SEC, "前"), ("after", OVERLAY_AFTER_SEC, "後")):
            command.add_argument(
                f"--{name}",
                type=float,
                default=default,
                metavar="秒",
                help=f"スロー動画で、ピークの何秒{word}まで見せるか（既定: {default}）",
            )

    start = add("start", "試合 1/3: 動画を変換して骨格を推定し、選手を選ぶ画像を作る（時間がかかる）")
    start.add_argument("input", help="mp4 か mov")
    start.add_argument("work_dir", help="結果を置く作業フォルダ（動画1本につき1つ）")
    start.add_argument(
        "--range",
        type=_range,
        action="append",
        required=True,
        metavar="立ち位置=開始-終了",
        help="分析する時間と、対象選手の立ち位置（near: 手前側、far: 奥側）。ゲームごとに書く",
    )
    start.add_argument("--backend", choices=BACKEND_NAMES, default=DEFAULT_BACKEND)
    start.add_argument("--overwrite", action="store_true", help="別の動画の作業フォルダを使い直す")

    track = add("track", "試合 2/3: 選手を追い、確認用の画像とスイングの候補を作る")
    track.add_argument("work_dir")
    track.add_argument("--hand", choices=HANDS, help="利き手（2回目からは省略できる）")
    track.add_argument(
        "--pick",
        type=_pick,
        action="append",
        metavar="時刻:番号",
        help="選手の指定。前回までの指定に追加される。番号 0 は「写っていない」",
    )
    add_stroke(track)
    add_sound(track)

    finish = add("finish", "試合 3/3: 番号でラベルを付け、集計とスロー動画を作る")
    finish.add_argument("work_dir")
    finish.add_argument("--ids", type=_ids, metavar="番号", help="対象の打法の候補の番号（例: 1,2,8-10）")
    finish.add_argument("--include", type=_ids, metavar="番号", help="今の選択に追加する番号")
    finish.add_argument("--exclude", type=_ids, metavar="番号", help="今の選択から外す番号")
    finish.add_argument(
        "--hit", type=_hit, action="append", metavar="番号:時刻", help="打った瞬間を直す（例: 28:5:41.74 か 28:341.74）"
    )
    finish.add_argument(
        "--add", type=_time, action="append", metavar="時刻", help="候補に漏れた場面の、打つ瞬間の時刻"
    )
    add_video_options(finish)
    add_stroke(finish)

    prepare = add("prepare", "工程ごと 1: 動画を分析用に変換する")
    prepare.add_argument("input", help="mp4 か mov")
    prepare.add_argument("work_dir", help="結果を置く作業フォルダ（動画1本につき1つ）")
    prepare.add_argument("--fps", type=float, help="変換後のフレームレート（省略時は元の動画に合わせる）")
    prepare.add_argument("--overwrite", action="store_true", help="別の動画の作業フォルダを使い直す")

    players = add("players", "工程ごと 2: 人物に番号を付けた画像を作る")
    players.add_argument("work_dir")
    players.add_argument("--time", type=float, required=True, help="画像の時刻（秒）")
    players.add_argument("--backend", choices=BACKEND_NAMES, default=DEFAULT_BACKEND)

    pose = add("pose", "工程ごと 3: 選んだ選手の骨格を推定する")
    pose.add_argument("work_dir")
    pose.add_argument(
        "--pick", type=_pick, action="append", required=True, metavar="時刻:番号", help="選手の指定（何度でも書ける）"
    )
    pose.add_argument("--backend", choices=BACKEND_NAMES, default=DEFAULT_BACKEND)

    detect = add("detect", "工程ごと 4: スイングの候補を探す")
    detect.add_argument("work_dir")
    detect.add_argument("--hand", choices=HANDS, required=True, help="利き手")
    add_stroke(detect)
    add_sound(detect)
    add_confidence(detect, DETECTION_MIN_CONFIDENCE)
    detect.add_argument("--height", type=float, help="手首の速さの下限（胴の長さ/秒）")
    detect.add_argument("--prominence", type=float, help="前後と比べたピークの高さの下限（胴の長さ/秒）")
    detect.add_argument("--distance-sec", type=float, help="候補どうしの最短の間隔（秒）")
    detect.add_argument("--smooth-window-sec", type=float, help="平滑化の窓（秒）")
    detect.add_argument("--overwrite", action="store_true", help="今の candidates.csv（ラベルを含む）を捨ててやり直す")

    metrics = add("metrics", "工程ごと 5: ラベルを付けた場面の指標を計算する")
    metrics.add_argument("work_dir")
    metrics.add_argument("--hand", choices=HANDS, help="利き手（省略時は detect で指定した手）")
    add_stroke(metrics)
    add_confidence(metrics)

    overlay = add("overlay", "工程ごと 6: 骨格付きのスロー動画を作る")
    overlay.add_argument("work_dir")
    add_video_options(overlay)
    add_stroke(overlay)
    add_confidence(overlay)

    summary = add("summary", "工程ごと 7: 場面ごとの表と全体の集計を作る")
    summary.add_argument("work_dir")
    add_stroke(summary)
    return parser


def _run(args: argparse.Namespace) -> None:
    if args.command == "start":
        _start(args)
    elif args.command == "track":
        _track(args)
    elif args.command == "finish":
        _finish(args)
    elif args.command == "prepare":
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
            use_sound=not args.no_sound,
        )
        label = get_stroke(args.stroke).label
        print(f"候補 {len(found)} 件: {args.work_dir}/candidates.csv、画像: {args.work_dir}/frames/")
        print(f"次は、画像を見て candidates.csv の label 欄に {label} と書いてください")
    elif args.command == "metrics":
        results = api.compute_metrics(args.work_dir, args.hand, args.min_confidence, args.stroke)
        print(f"{len(results)} 場面の指標を計算しました")
    elif args.command == "overlay":
        for path in api.render_overlay(
            args.work_dir,
            args.speed,
            args.stroke,
            args.min_confidence,
            Progress("スロー動画"),
            args.before,
            args.after,
        ):
            print(f"スロー動画: {path}")
    elif args.command == "summary":
        _print_summary(api.summarize(args.work_dir, args.stroke), args)


def _start(args: argparse.Namespace) -> None:
    images = workflow.start_match(
        args.input,
        args.work_dir,
        args.range,
        args.backend,
        args.overwrite,
        Progress("動画の変換"),
        Progress("骨格推定"),
    )
    print("骨格推定が終わりました。次の画像を開き、分析する選手の番号を確かめてください（すべて同じ1人）")
    _print_images(images)
    print(f"次は `stroke track {args.work_dir} --hand right {_pick_example(images)}`（写っていなければ番号を 0 にする）")


def _track(args: argparse.Namespace) -> None:
    result = workflow.track_match(
        args.work_dir, args.hand, args.pick, args.stroke, Progress("候補の画像"), not args.no_sound
    )
    for game, coverage in result.coverage:
        name = f"{format_time(game.start_sec)}-{format_time(game.end_sec)}（{SIDES[game.side]}）"
        print(f"{name}: " + ("選手の指定がまだありません" if coverage is None else f"追えた割合 {coverage:.0%}"))
    for warning in result.warnings:
        print(f"注意: {warning}")
    if result.images:
        print("次の画像で選手を確かめ、--pick を追加してやり直すと、結果が良くなります")
        _print_images(result.images)
        if result.remaining:
            print(f"  ほかに {result.remaining} か所あります。指定を追加した後に、続きを表示します")
        print(f"  例: `stroke track {args.work_dir} {_pick_example(result.images)}`（写っていなければ番号を 0 にする）")
    print(f"候補 {len(result.candidates)} 件。一覧の画像: {args.work_dir}/pages/")
    unsure = sum(c.hit_by == HIT_BY_SPEED for c in result.candidates)
    if unsure:
        print(f"  うち {unsure} 件は、打った瞬間を音で決められませんでした（画像の時刻に ? が付きます）")
    print(f"選手が合っていれば、次は `stroke finish {args.work_dir} --ids 番号,番号`")


def _finish(args: argparse.Namespace) -> None:
    result = workflow.finish_match(
        args.work_dir,
        args.ids,
        args.add,
        args.stroke,
        args.speed,
        Progress("スロー動画"),
        args.before,
        args.after,
        args.include,
        args.exclude,
        dict(args.hit or []),
    )
    for scene in result.added:
        print(f"{format_time(scene.peak_sec)} の場面を {scene.id} 番として追加しました")
    _print_summary(result.summary, args)
    for path in result.videos:
        print(f"スロー動画: {path}")


def _print_images(images: list[workflow.SelectionImage]) -> None:
    for image in images:
        print(f"  {format_time(image.time_sec)}（{SIDES[image.game.side]}）{image.reason}: {image.path}")


def _pick_example(images: list[workflow.SelectionImage]) -> str:
    return " ".join(f"--pick {format_time(image.time_sec)}:番号" for image in images)


def _print_summary(summary: Summary, args: argparse.Namespace) -> None:
    print(f"{summary.scene_count} 場面の集計（{NOTE_2D}）")
    side = None
    for row in summary.rows:
        if row.side != side:
            side = row.side
            if side in SIDES:
                print(f"【{SIDES[side]}】")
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
