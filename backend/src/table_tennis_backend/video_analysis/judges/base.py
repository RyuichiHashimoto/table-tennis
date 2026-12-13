"""ポイント判定器のインターフェース。"""

from typing import Protocol

from table_tennis_backend.video_analysis.schemas import PointJudgment, RallySegment


class PointJudge(Protocol):
    def judge(self, video_path: str, segment: RallySegment, rally_no: int) -> PointJudgment: ...
