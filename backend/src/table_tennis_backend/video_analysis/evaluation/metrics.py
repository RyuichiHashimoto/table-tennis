"""ラリー区間とポイント判定の比較指標。"""

from __future__ import annotations

from statistics import mean
from typing import Any

from table_tennis_backend.video_analysis.schemas import EvaluationReport, RallyPrediction


def interval_iou(first: tuple[float, float], second: tuple[float, float]) -> float:
    overlap = max(0.0, min(first[1], second[1]) - max(first[0], second[0]))
    union = max(first[1], second[1]) - min(first[0], second[0])
    return overlap / union if union > 0 else 0.0


def evaluate_predictions(
    truth: list[dict[str, Any]],
    predictions: list[RallyPrediction],
    *,
    minimum_iou: float = 0.5,
) -> EvaluationReport:
    candidates: list[tuple[float, int, int]] = []
    for truth_index, expected in enumerate(truth):
        for prediction_index, predicted in enumerate(predictions):
            iou = interval_iou(
                (float(expected["start_sec"]), float(expected["end_sec"])),
                (predicted.start_sec, predicted.end_sec),
            )
            if iou >= minimum_iou:
                candidates.append((iou, truth_index, prediction_index))
    used_truth: set[int] = set()
    used_predictions: set[int] = set()
    matches: list[tuple[int, int]] = []
    for _, truth_index, prediction_index in sorted(candidates, reverse=True):
        if truth_index in used_truth or prediction_index in used_predictions:
            continue
        used_truth.add(truth_index)
        used_predictions.add(prediction_index)
        matches.append((truth_index, prediction_index))

    matched = len(matches)
    precision = matched / len(predictions) if predictions else 0.0
    recall = matched / len(truth) if truth else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    start_errors = [
        abs(float(truth[t]["start_sec"]) - predictions[p].start_sec) for t, p in matches
    ]
    end_errors = [abs(float(truth[t]["end_sec"]) - predictions[p].end_sec) for t, p in matches]
    winner_pairs = [
        (str(truth[t].get("point_winner") or "unknown"), predictions[p].point_winner)
        for t, p in matches
        if predictions[p].point_winner != "unknown"
    ]
    winner_accuracy = (
        sum(expected == actual for expected, actual in winner_pairs) / len(winner_pairs)
        if winner_pairs
        else None
    )
    return EvaluationReport(
        true_segments=len(truth),
        predicted_segments=len(predictions),
        matched_segments=matched,
        segment_precision=round(precision, 4),
        segment_recall=round(recall, 4),
        segment_f1=round(f1, 4),
        start_mae_sec=round(mean(start_errors), 4) if start_errors else None,
        end_mae_sec=round(mean(end_errors), 4) if end_errors else None,
        point_winner_accuracy=round(winner_accuracy, 4) if winner_accuracy is not None else None,
    )
