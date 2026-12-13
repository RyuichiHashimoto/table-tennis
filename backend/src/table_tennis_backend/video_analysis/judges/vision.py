"""専用Visionポイント判定の保守的なベースライン。"""

from table_tennis_backend.video_analysis.schemas import PointJudgment, RallySegment


class VisionPointJudge:
    """OCR/追跡器を追加するための初期実装。

    動き量だけでは得点者を裏付けられないため、現段階ではunknownを返す。
    誤った教師データを生成しないことを、見かけのカバレッジより優先する。
    """

    def judge(self, video_path: str, segment: RallySegment, rally_no: int) -> PointJudgment:
        return PointJudgment(
            set_no=None,
            server="unknown",
            point_winner="unknown",
            end_reason="unknown",
            end_side="",
            rally_len_bucket="",
            result_tags=[],
            confidence=0.0,
            evidence=["scoreboard OCR and player mapping are not configured"],
        )
