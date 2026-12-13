"""登録済みラリーを比較実験の正解データとして読み込む。"""

from typing import Any

import pandas as pd

from table_tennis_backend.match.models import fetch_rallies


def load_ground_truth(match_uuid: str) -> list[dict[str, Any]]:
    frame = fetch_rallies(match_uuid)
    if frame.empty:
        return []
    rows = frame.copy()
    rows["t_start"] = pd.to_numeric(rows["t_start"], errors="coerce")
    rows["t_end"] = pd.to_numeric(rows["t_end"], errors="coerce")
    rows = rows.dropna(subset=["t_start", "t_end"])
    rows = rows[rows["t_end"] > rows["t_start"]].sort_values(["t_start", "id"])
    return [
        {
            "id": int(row["id"]),
            "start_sec": float(row["t_start"]),
            "end_sec": float(row["t_end"]),
            "point_winner": str(row.get("point_winner") or "unknown"),
        }
        for _, row in rows.iterrows()
    ]
