import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from table_tennis_backend.video_analysis.evaluation.metrics import evaluate_predictions, interval_iou
from table_tennis_backend.video_analysis.merge import merge_segments
from table_tennis_backend.video_analysis.preprocessing import MotionSample
from table_tennis_backend.video_analysis.schemas import PointJudgment, RallyPrediction, RallySegment, SourceVideo
from table_tennis_backend.video_analysis.service import analyze_video
from table_tennis_backend.video_analysis.segmenters.vision import segments_from_motion
from table_tennis_backend.video_analysis.source import VideoSourceError, resolve_source_url


def prediction(start: float, end: float, winner: str = "me") -> RallyPrediction:
    return RallyPrediction(
        rally_no=1,
        start_sec=start,
        end_sec=end,
        segment_confidence=0.9,
        clip_path="clip.mp4",
        set_no=1,
        server="unknown",
        point_winner=winner,
        end_reason="unknown",
        end_side="",
        rally_len_bucket="",
        result_tags=[],
        confidence=0.8,
        evidence=[],
    )


class SegmentMergeTest(unittest.TestCase):
    def test_merges_overlapping_chunk_predictions(self) -> None:
        segments = merge_segments([
            RallySegment(start_sec=10, end_sec=15, confidence=0.8, evidence=["a"]),
            RallySegment(start_sec=10.2, end_sec=15.1, confidence=0.9, evidence=["b"]),
        ])
        self.assertEqual(1, len(segments))
        self.assertEqual(["a", "b"], segments[0].evidence)


class VisionSegmenterTest(unittest.TestCase):
    def test_groups_nearby_motion_samples(self) -> None:
        samples = [MotionSample(time_sec=i * 0.5, score=0.005) for i in range(20)]
        for index in range(4, 11):
            samples[index] = MotionSample(time_sec=index * 0.5, score=0.04)
        segments = segments_from_motion(samples, duration_sec=10, threshold_multiplier=2)
        self.assertEqual(1, len(segments))
        self.assertLessEqual(segments[0].start_sec, 2.0)
        self.assertGreaterEqual(segments[0].end_sec, 5.0)


class SourceResolverTest(unittest.TestCase):
    @patch("table_tennis_backend.video_analysis.source.fetch_match_input_state")
    def test_resolves_match_edit_url_to_youtube(self, fetch_state) -> None:
        fetch_state.return_value = {"youtubeUrl": "https://youtu.be/example"}
        url, match_uuid = resolve_source_url(
            "http://localhost:4200/match/54141756-a99c-47ce-8d4d-8c116da82d0a/edit"
        )
        self.assertEqual("https://youtu.be/example", url)
        self.assertEqual("54141756-a99c-47ce-8d4d-8c116da82d0a", match_uuid)

    @patch("table_tennis_backend.video_analysis.source.fetch_match_input_state", return_value={})
    def test_rejects_match_without_video(self, _fetch_state) -> None:
        with self.assertRaises(VideoSourceError):
            resolve_source_url(
                "http://localhost/match/54141756-a99c-47ce-8d4d-8c116da82d0a/edit"
            )


class EvaluationTest(unittest.TestCase):
    def test_interval_iou(self) -> None:
        self.assertAlmostEqual(0.5, interval_iou((0, 3), (1, 4)))

    def test_calculates_detection_and_winner_metrics(self) -> None:
        truth = [{"start_sec": 10, "end_sec": 15, "point_winner": "me"}]
        report = evaluate_predictions(truth, [prediction(10.1, 15.1)])
        self.assertEqual(1.0, report.segment_f1)
        self.assertEqual(1.0, report.point_winner_accuracy)


class VisionPointJudgmentTest(unittest.TestCase):
    def test_point_schema_accepts_explicit_unknown(self) -> None:
        judgment = PointJudgment(
            set_no=None,
            server="unknown",
            point_winner="unknown",
            end_reason="unknown",
            end_side="",
            rally_len_bucket="",
            result_tags=[],
            confidence=0,
            evidence=[],
        )
        self.assertEqual("unknown", judgment.point_winner)

    def test_llm_schemas_forbid_unspecified_properties(self) -> None:
        self.assertFalse(PointJudgment.model_json_schema()["additionalProperties"])


class ServiceTest(unittest.TestCase):
    @patch("table_tennis_backend.video_analysis.service.export_video_segments")
    @patch("table_tennis_backend.video_analysis.service._build_judge")
    @patch("table_tennis_backend.video_analysis.service._build_segmenter")
    @patch("table_tennis_backend.video_analysis.service.prepare_source")
    def test_orchestrates_shared_pipeline(self, prepare, build_segmenter, build_judge, export) -> None:
        prepare.return_value = SourceVideo(
            requested_url="https://youtu.be/example",
            resolved_url="https://youtu.be/example",
            local_path="/tmp/source.mp4",
            duration_sec=30,
        )
        segment = RallySegment(start_sec=5, end_sec=10, confidence=0.8, evidence=[])
        build_segmenter.return_value.detect.return_value = [segment]
        build_judge.return_value.judge.return_value = PointJudgment(
            set_no=1,
            server="me",
            point_winner="me",
            end_reason="opponent_error",
            end_side="",
            rally_len_bucket="",
            result_tags=["opponent_error"],
            confidence=0.9,
            evidence=["score changed"],
        )
        export.return_value = {"clip_paths": ["/tmp/clip.mp4"]}
        with TemporaryDirectory() as output_root:
            result = analyze_video(
                "https://youtu.be/example",
                segmenter="vision",
                point_judge="llm",
                output_root=output_root,
            )
            self.assertEqual(1, len(result.rallies))
            self.assertEqual("me", result.rallies[0].point_winner)
            self.assertTrue((Path(result.output_dir) / "rallies.json").exists())


if __name__ == "__main__":
    unittest.main()
