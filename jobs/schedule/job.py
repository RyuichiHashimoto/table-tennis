"""大会日程の日次ジョブを起動するコマンド。"""

from __future__ import annotations

import logging
import sys

from jobs.schedule.service import run_schedule_import


def main() -> int:
    """日程収集を実行し、機械可読な結果を標準出力へ表示する。"""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        summary = run_schedule_import()
    except Exception:
        logging.exception("大会日程ジョブの起動に失敗しました")
        return 1

    print(summary.model_dump_json(indent=2))
    if not summary.succeeded:
        logging.error("一部の収集元で大会日程の取得に失敗しました")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
