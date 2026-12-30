"""公開用の起動時に、一覧ファイルの内容を参照サイトのテーブルへ反映する。"""

from __future__ import annotations

import logging
import sys

from jobs.schedule.approved_sources import load_approved_sources, sources_locked
from table_tennis_backend.schedule.store import sync_schedule_sources

logger = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        if not sources_locked():
            logger.info("収集元を固定していないため、参照サイトは変更しません")
            return 0
        sources = load_approved_sources()
        sync_schedule_sources([source.model_dump() for source in sources])
    except Exception:
        logger.exception("参照サイトの反映に失敗しました")
        return 1
    logger.info("参照サイトを一覧の %d 件に合わせました", len(sources))
    return 0


if __name__ == "__main__":
    sys.exit(main())
