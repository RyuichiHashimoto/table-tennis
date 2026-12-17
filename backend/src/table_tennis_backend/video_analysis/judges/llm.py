"""ラリー前後のフレームをLLMで意味判定する。"""

from table_tennis_backend.video_analysis.llm_client import structured_response
from table_tennis_backend.video_analysis.preprocessing import contact_sheet_data_urls
from table_tennis_backend.video_analysis.schemas import PointJudgment, RallySegment


class LLMPointJudge:
    def __init__(self, *, context_before_sec: float = 3, context_after_sec: float = 5, frame_interval_sec: float = 0.5):
        self.context_before_sec = context_before_sec
        self.context_after_sec = context_after_sec
        self.frame_interval_sec = frame_interval_sec

    def judge(self, video_path: str, segment: RallySegment, rally_no: int) -> PointJudgment:
        start = max(segment.start_sec - self.context_before_sec, 0)
        end = segment.end_sec + self.context_after_sec
        images = contact_sheet_data_urls(video_path, start, end, interval_sec=self.frame_interval_sec)
        result = structured_response(
            instructions=(
                "あなたは卓球のポイント記録担当です。時刻入り連続フレームから、サーバー、得点者、"
                "得点理由を判定してください。me/opの選手対応が映像だけで確定できなければunknownにしてください。"
                "スコア表示の差分を最優先し、リプレイを新しいポイントとして扱わないでください。"
                "根拠が不足する項目は推測せずunknownまたは空文字列にしてください。"
            ),
            prompt=(
                f"ラリー候補{rally_no}: {segment.start_sec:.3f}〜{segment.end_sec:.3f}秒。"
                "前後の文脈を含むフレームから1ポイント分を判定してください。"
            ),
            image_data_urls=images,
            schema_model=PointJudgment,
            schema_name="table_tennis_point_judgment",
        )
        assert isinstance(result, PointJudgment)
        return result
