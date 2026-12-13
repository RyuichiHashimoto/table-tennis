"""動画分析ジョブのコマンドライン入口。"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

from table_tennis_backend.video_analysis.evaluation import evaluate_predictions, load_ground_truth
from table_tennis_backend.video_analysis.output import write_json
from table_tennis_backend.video_analysis.service import DEFAULT_OUTPUT_ROOT, analyze_video


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="未解析の卓球動画からラリー情報を生成します")
    parser.add_argument("--url", required=True, help="YouTube URL、試合編集URL、またはローカル動画")
    parser.add_argument("--segmenter", choices=("llm", "vision"), default="llm")
    parser.add_argument("--point-judge", choices=("llm", "vision"), default="llm")
    parser.add_argument("--output-root", default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--evaluate-match", help="登録済みラリーと比較する試合UUID")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        args = _parse_args(argv)
        result = analyze_video(
            args.url,
            segmenter=args.segmenter,
            point_judge=args.point_judge,
            output_root=args.output_root,
        )
        if args.evaluate_match:
            truth = load_ground_truth(args.evaluate_match)
            report = evaluate_predictions(truth, result.rallies)
            write_json(Path(result.output_dir) / "evaluation.json", report)
            logging.info("evaluation: %s", report.model_dump_json())
        print(result.model_dump_json(indent=2))
        return 0 if result.rallies else 2
    except Exception:
        logging.exception("動画分析ジョブに失敗しました")
        return 1


if __name__ == "__main__":
    sys.exit(main())
