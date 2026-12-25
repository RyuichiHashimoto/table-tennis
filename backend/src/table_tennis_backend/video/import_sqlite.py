"""動画用 SQLite（tt_analyzer.db）のダウンロード済み動画の記録を PostgreSQL へ写す。

使い方（backend コンテナの中で、版 0003 を適用したあとに 1 回だけ実行する）:
    python -m table_tennis_backend.video.import_sqlite /app/data/tt_analyzer.db

同じ local_path の記録が PostgreSQL にすでにあれば、上書きせずに飛ばす。
何度実行しても記録は重複しない。SQLite のファイルは読むだけで変更しない。
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from pathlib import Path
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from table_tennis_backend.common.postgresqldb import get_engine
from table_tennis_backend.video.store import DownloadedVideo


SQLITE_TABLE = "downloaded_videos"
# 写すカラム。古い SQLite には区間情報の 2 カラムが無いことがある
COPY_COLUMNS = (
    "video_id",
    "title",
    "source_url",
    "local_path",
    "uploader",
    "duration",
    "downloaded_at",
    "match_segments_json",
    "match_segments_updated_at",
)
REQUIRED_COLUMNS = {"source_url", "local_path", "downloaded_at"}

logger = logging.getLogger(__name__)


def read_sqlite_videos(sqlite_path: Path) -> list[dict[str, Any]]:
    """SQLite からダウンロード済み動画の記録を読む（読み取り専用で開く）。"""
    if not sqlite_path.is_file():
        raise FileNotFoundError(f"SQLite のファイルがありません: {sqlite_path}")
    connection = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
    try:
        connection.row_factory = sqlite3.Row
        table_exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (SQLITE_TABLE,)
        ).fetchone()
        if table_exists is None:
            return []
        present = {row["name"] for row in connection.execute(f"PRAGMA table_info({SQLITE_TABLE})")}
        lacking = REQUIRED_COLUMNS - present
        if lacking:
            raise ValueError(f"SQLite の {SQLITE_TABLE} に必要なカラムがありません: {', '.join(sorted(lacking))}")
        columns = [column for column in COPY_COLUMNS if column in present]
        # カラム名は上の固定の一覧から選んだものだけを使う
        rows = connection.execute(f"SELECT {', '.join(columns)} FROM {SQLITE_TABLE} ORDER BY id").fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def import_videos(videos: list[dict[str, Any]]) -> int:
    """記録を PostgreSQL へ写し、新しく追加した件数を返す。"""
    if not videos:
        return 0
    statement = (
        insert(DownloadedVideo)
        .values(videos)
        .on_conflict_do_nothing(index_elements=[DownloadedVideo.local_path])
        .returning(DownloadedVideo.id)
    )
    with Session(get_engine()) as session:
        inserted = len(session.execute(statement).all())
        session.commit()
    return inserted


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="tt_analyzer.db の動画の記録を PostgreSQL へ写します")
    parser.add_argument("sqlite_path", type=Path, help="tt_analyzer.db のパス")
    args = parser.parse_args(argv)
    try:
        videos = read_sqlite_videos(args.sqlite_path)
        inserted = import_videos(videos)
    except Exception:
        logger.exception("動画の記録を写せませんでした")
        return 1
    logger.info("SQLite の記録 %d 件のうち、%d 件を追加しました（残りはすでにありました）", len(videos), inserted)
    return 0


if __name__ == "__main__":
    sys.exit(main())
