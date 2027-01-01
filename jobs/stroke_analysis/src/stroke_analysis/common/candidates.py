"""candidates.csv の読み書きと、候補ごとのコマ送り画像。"""

from __future__ import annotations

import csv
from dataclasses import replace
import io
import math
from pathlib import Path
import unicodedata

import cv2
import numpy as np

from stroke_analysis.common.config import MIN_KEYPOINT_CONFIDENCE, SwingParams
from stroke_analysis.common.drawing import CENTER_COLOR, HIGHLIGHT_COLOR, draw_skeleton, draw_text
from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.ranges import format_time
from stroke_analysis.common.schemas import (
    HIT_BY_SOUND,
    HIT_BY_SPEED,
    HIT_BY_USER,
    PoseSequence,
    ProgressCallback,
    SwingCandidate,
)
from stroke_analysis.common.video import FrameReader
from stroke_analysis.common.workdir import WorkDir, replace_when_done

COLUMNS = ["id", "start_sec", "peak_sec", "end_sec", "label", "hit_by"]
CSV_ENCODING = "utf-8-sig"  # Excel で開いても文字化けしない

SAME_SCENE_SEC = 0.15  # 候補を探し直したとき、同じ場面とみなすピークのずれ

SHEET_COLUMNS, SHEET_ROWS = 4, 2
PEAK_CELL = 4  # コマ送り画像の何番目にピークを置くか（0から数える）
CELL_WIDTH, CELL_HEIGHT = 320, 320
# 一覧画像：1枚に12件、1件につき5コマを並べる
PAGE_COLUMNS, PAGE_ROWS = 2, 6
PAGE_CELLS = (0, 2, PEAK_CELL, 5, 7)  # コマ送り画像の何番目を使うか
PAGE_CELL_SIZE = 180
PAGE_GAP = 12
CROP_MARGIN = 1.5  # 選手の身長の何倍の範囲を切り出すか


def write_candidates(path: Path, candidates: list[SwingCandidate]) -> None:
    with replace_when_done(path) as partial, partial.open("w", encoding=CSV_ENCODING, newline="") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        for c in candidates:
            writer.writerow([c.id, f"{c.start_sec:.3f}", f"{c.peak_sec:.3f}", f"{c.end_sec:.3f}", c.label, c.hit_by])


def read_candidates(path: Path, params: SwingParams, duration_sec: float) -> list[SwingCandidate]:
    """利用者が直した CSV を読む。追加した行の番号・開始・終了は、空でもよい。"""
    raw = path.read_bytes()
    try:
        text = raw.decode(CSV_ENCODING)
    except UnicodeDecodeError:
        text = raw.decode("cp932", errors="replace")  # Excel で保存し直した場合
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in ("peak_sec", "label") if c not in (reader.fieldnames or [])]
    if missing:
        raise StrokeAnalysisError(f"{path} に列がありません: {', '.join(missing)}")

    rows = []
    for row in reader:
        cells = {
            key: unicodedata.normalize("NFKC", value or "").strip()
            for key, value in row.items()
            if key and not isinstance(value, list)
        }
        if any(cells.values()):
            rows.append((reader.line_num, cells))

    def number(line: int, cells: dict[str, str], column: str, default: float | None = None) -> float:
        value = cells.get(column, "")
        if not value and default is not None:
            return default
        try:
            result = float(value)
        except ValueError:
            result = math.nan
        if not math.isfinite(result):
            raise StrokeAnalysisError(f"{path} の {line} 行目: {column} に数字を入れてください（今の値: {value!r}）")
        return result

    used = {int(number(line, cells, "id")) for line, cells in rows if cells.get("id")}
    next_id = max(used, default=0) + 1
    seen: set[int] = set()
    candidates = []
    for line, cells in rows:
        if cells.get("id"):
            row_id = int(number(line, cells, "id"))
        else:
            row_id, next_id = next_id, next_id + 1
        if row_id in seen:
            raise StrokeAnalysisError(f"{path} の {line} 行目: 番号 {row_id} が重複しています")
        seen.add(row_id)
        peak = number(line, cells, "peak_sec")
        start = number(line, cells, "start_sec", max(0.0, peak - params.before_sec))
        end = number(line, cells, "end_sec", min(duration_sec, peak + params.after_sec))
        if not 0 <= start <= peak <= end or start >= end or peak > duration_sec:
            raise StrokeAnalysisError(
                f"{path} の {line} 行目: 開始 ≦ ピーク ≦ 終了、かつ動画の長さ（{duration_sec:.2f} 秒）以内にしてください"
            )
        hit_by = cells.get("hit_by", "")
        if hit_by not in (HIT_BY_SPEED, HIT_BY_SOUND):
            hit_by = HIT_BY_USER
        candidates.append(
            SwingCandidate(row_id, start, peak, min(end, duration_sec), cells["label"].lower(), hit_by)
        )
    return sorted(candidates, key=lambda c: c.peak_sec)


def keep_labels(found: list[SwingCandidate], labeled: list[SwingCandidate]) -> list[SwingCandidate]:
    """探し直した候補に、前のラベルと、手で直した時刻を引き継ぐ。"""
    result = list(found)
    for scene in labeled:
        near = [
            i for i, c in enumerate(result) if not c.label and abs(c.peak_sec - scene.peak_sec) <= SAME_SCENE_SEC
        ]
        if near:
            index = min(near, key=lambda i: abs(result[i].peak_sec - scene.peak_sec))
            result[index] = replace(scene, id=result[index].id)
        else:
            result.append(replace(scene, id=max((c.id for c in result), default=0) + 1))
    return sorted(result, key=lambda c: c.peak_sec)


def _sheet_frames(candidate: SwingCandidate, fps: float, frame_count: int) -> list[int]:
    """コマ送り画像に使うフレーム。PEAK_CELL 番目が必ずピークになる。"""
    before = np.linspace(candidate.start_sec, candidate.peak_sec, PEAK_CELL + 1)
    after = np.linspace(candidate.peak_sec, candidate.end_sec, SHEET_COLUMNS * SHEET_ROWS - PEAK_CELL)[1:]
    return [min(round(t * fps), frame_count - 1) for t in (*before, *after)]


def _crop(image: np.ndarray, boxes: np.ndarray) -> np.ndarray:
    """場面を通して同じ範囲を切り出す。選手の位置が分からなければ全体を使う。"""
    boxes = boxes[np.isfinite(boxes[:, 0])]
    height, width = image.shape[:2]
    if len(boxes):
        center = np.median((boxes[:, :2] + boxes[:, 2:]) / 2, axis=0)
        half = CROP_MARGIN * np.median(boxes[:, 3] - boxes[:, 1]) / 2
        x1, y1 = max(0, int(center[0] - half)), max(0, int(center[1] - half))
        x2, y2 = min(width, int(center[0] + half)), min(height, int(center[1] + half))
        image = image[y1:y2, x1:x2]
    scale = min(CELL_WIDTH / image.shape[1], CELL_HEIGHT / image.shape[0])
    resized = cv2.resize(image, (max(1, int(image.shape[1] * scale)), max(1, int(image.shape[0] * scale))))
    cell = np.zeros((CELL_HEIGHT, CELL_WIDTH, 3), dtype=np.uint8)
    top, left = (CELL_HEIGHT - resized.shape[0]) // 2, (CELL_WIDTH - resized.shape[1]) // 2
    cell[top : top + resized.shape[0], left : left + resized.shape[1]] = resized
    return cell


def write_contact_sheets(
    work: WorkDir, pose: PoseSequence, candidates: list[SwingCandidate], on_progress: ProgressCallback | None = None
) -> None:
    """候補ごとのコマ送り画像と、12件ずつ並べた一覧を作る。"""
    work.frames.mkdir(exist_ok=True)
    work.pages.mkdir(exist_ok=True)
    per_page = PAGE_COLUMNS * PAGE_ROWS
    strips: list[np.ndarray] = []
    for old in [*work.frames.glob("swing_*.jpg"), *work.pages.glob("page_*.jpg")]:  # 前回の候補の画像を残すと、番号が食い違う
        old.unlink()
    points = pose.reliable_keypoints(MIN_KEYPOINT_CONFIDENCE)
    with FrameReader(work.video) as reader:
        for done, candidate in enumerate(candidates, start=1):
            wanted = _sheet_frames(candidate, pose.fps, pose.frame_count)
            boxes = pose.boxes[wanted[0] : wanted[-1] + 1]
            cells: dict[int, np.ndarray] = {}
            for index, frame in reader.read_range(wanted[0], wanted[-1] + 1):
                if index in wanted:
                    draw_skeleton(frame, points[index])
                    cells[index] = _crop(frame, boxes)
            hit_text = "HIT?" if candidate.hit_by == HIT_BY_SPEED else "HIT"  # ? は音で確かめられなかった印
            images = []
            for position, index in enumerate(wanted):
                cell = cells[index].copy()
                is_peak = position == PEAK_CELL
                text = f"{index / pose.fps:.2f}s" + (f" {hit_text}" if is_peak else "")
                draw_text(cell, text, (0, 0), 14, HIGHLIGHT_COLOR if is_peak else CENTER_COLOR)
                if is_peak:
                    cv2.rectangle(cell, (0, 0), (CELL_WIDTH - 1, CELL_HEIGHT - 1), HIGHLIGHT_COLOR, 3)
                images.append(cell)
            rows = [np.hstack(images[r * SHEET_COLUMNS : (r + 1) * SHEET_COLUMNS]) for r in range(SHEET_ROWS)]
            path = work.frames / f"swing_{candidate.id:03d}.jpg"
            if not cv2.imwrite(str(path), np.vstack(rows)):
                raise StrokeAnalysisError(f"画像を保存できません: {path}")
            strips.append(_page_strip(candidate, images))
            if len(strips) == per_page or done == len(candidates):
                _write_page(work.pages / f"page_{(done - 1) // per_page + 1:02d}.jpg", strips)
                strips = []
            if on_progress:
                on_progress(done, len(candidates))


def _page_strip(candidate: SwingCandidate, images: list[np.ndarray]) -> np.ndarray:
    size = (PAGE_CELL_SIZE, PAGE_CELL_SIZE)
    strip = np.hstack([cv2.resize(images[i], size, interpolation=cv2.INTER_AREA) for i in PAGE_CELLS])
    title = f"#{candidate.id}  {format_time(candidate.peak_sec)}" + ("  ?" if candidate.hit_by == HIT_BY_SPEED else "")
    draw_text(strip, title, (0, PAGE_CELL_SIZE), 20, HIGHLIGHT_COLOR)
    return strip


def _write_page(path: Path, strips: list[np.ndarray]) -> None:
    height, width = (size + PAGE_GAP for size in strips[0].shape[:2])
    page = np.full((math.ceil(len(strips) / PAGE_COLUMNS) * height, PAGE_COLUMNS * width, 3), 60, dtype=np.uint8)
    for i, strip in enumerate(strips):
        row, column = divmod(i, PAGE_COLUMNS)
        page[row * height : (row + 1) * height - PAGE_GAP, column * width : (column + 1) * width - PAGE_GAP] = strip
    if not cv2.imwrite(str(path), page):
        raise StrokeAnalysisError(f"画像を保存できません: {path}")
