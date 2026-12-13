"""時刻入りフレームをマルチモーダルLLMで判定する区間検出器。"""

from __future__ import annotations

from table_tennis_backend.video_analysis.llm_client import structured_response
from table_tennis_backend.video_analysis.merge import merge_segments
from table_tennis_backend.video_analysis.preprocessing import contact_sheet_data_urls
from table_tennis_backend.video_analysis.schemas import RallySegment, SegmentBatch


class LLMRallySegmenter:
    def __init__(self, *, chunk_sec: float = 60, overlap_sec: float = 5, frame_interval_sec: float = 1):
        if chunk_sec <= overlap_sec:
            raise ValueError("chunk_sec must be greater than overlap_sec")
        self.chunk_sec = chunk_sec
        self.overlap_sec = overlap_sec
        self.frame_interval_sec = frame_interval_sec

    def detect(self, video_path: str, duration_sec: float) -> list[RallySegment]:
        candidates: list[RallySegment] = []
        start = 0.0
        while start < duration_sec:
            end = min(start + self.chunk_sec, duration_sec)
            images = contact_sheet_data_urls(
                video_path,
                start,
                end,
                interval_sec=self.frame_interval_sec,
            )
            if images:
                batch = structured_response(
                    instructions=(
                        "あなたは卓球映像の時間区間アノテーターです。時刻が描かれた連続フレームだけを根拠に、"
                        "サーブ開始から得点が決まるまでを1ラリーとして抽出してください。練習、休憩、リプレイ、"
                        "選手紹介は除外してください。不明な候補を推測で追加しないでください。"
                    ),
                    prompt=(
                        f"対象は動画の {start:.2f} 秒から {end:.2f} 秒です。"
                        "start_sec/end_secは動画全体の絶対秒で返してください。"
                    ),
                    image_data_urls=images,
                    schema_model=SegmentBatch,
                    schema_name="table_tennis_rally_segments",
                )
                assert isinstance(batch, SegmentBatch)
                candidates.extend(
                    segment
                    for segment in batch.segments
                    if start <= segment.start_sec < segment.end_sec <= end + 0.5
                )
            if end >= duration_sec:
                break
            start += self.chunk_sec - self.overlap_sec
        return merge_segments(candidates)
