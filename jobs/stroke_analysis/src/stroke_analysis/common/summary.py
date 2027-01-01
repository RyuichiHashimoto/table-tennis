"""場面ごとの指標と、全体の集計の書き出し。"""

from __future__ import annotations

import csv
import math
from pathlib import Path

import numpy as np

from stroke_analysis.common.config import NOTE_2D
from stroke_analysis.common.schemas import MetricField, Summary, SummaryRow, SwingMetrics
from stroke_analysis.common.workdir import replace_when_done

CSV_ENCODING = "utf-8-sig"


def _cell(value: float) -> str:
    return f"{value:.4f}" if math.isfinite(value) else ""  # 欠損は空欄


def summarize_scenes(stroke: str, scenes: list[SwingMetrics], fields: list[MetricField]) -> Summary:
    summary = Summary(stroke=stroke, scene_count=len(scenes))
    # 写る角度が違う手前側と奥側を混ぜない
    for side in dict.fromkeys(scene.side for scene in scenes):
        for field in fields:
            values = np.array([scene.values[field.name] for scene in scenes if scene.side == side], dtype=float)
            values = values[np.isfinite(values)]
            q1, median, q3 = np.percentile(values, [25, 50, 75]) if len(values) else (math.nan,) * 3
            numbers = (len(values), float(median), float(q1), float(q3))
            summary.rows.append(SummaryRow(side, field.name, field.unit, *numbers, field.description))
    return summary


def write_scene_csv(path: Path, scenes: list[SwingMetrics], fields: list[MetricField]) -> None:
    with replace_when_done(path) as partial, partial.open("w", encoding=CSV_ENCODING, newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["id", "side", "peak_sec", *(f.name for f in fields), "note"])
        for scene in scenes:
            cells = [_cell(scene.values[f.name]) for f in fields]
            writer.writerow([scene.id, scene.side, f"{scene.peak_sec:.3f}", *cells, NOTE_2D])


def write_summary_csv(path: Path, summary: Summary) -> None:
    with replace_when_done(path) as partial, partial.open("w", encoding=CSV_ENCODING, newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["side", "metric", "unit", "count", "median", "q1", "q3", "iqr", "description", "note"])
        for row in summary.rows:
            numbers = [_cell(v) for v in (row.median, row.q1, row.q3, row.iqr)]
            writer.writerow([row.side, row.metric, row.unit, row.count, *numbers, row.description, NOTE_2D])
