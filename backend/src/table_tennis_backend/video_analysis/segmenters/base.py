"""ラリー区間検出器のインターフェース。"""

from typing import Protocol

from table_tennis_backend.video_analysis.schemas import RallySegment


class RallySegmenter(Protocol):
    def detect(self, video_path: str, duration_sec: float) -> list[RallySegment]: ...
