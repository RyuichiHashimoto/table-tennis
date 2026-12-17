"""動画用 SQLite（tt_analyzer.db）のエンジン生成とセッションコンテキストマネージャー。"""

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from table_tennis_backend.common.models import VideoBase

VIDEO_DB_PATH = Path(os.getenv("VIDEO_DB_PATH", "tt_analyzer.db"))

_video_engine: Engine | None = None


def video_engine() -> Engine:
    global _video_engine
    if _video_engine is None:
        _video_engine = create_engine(
            f"sqlite:///{VIDEO_DB_PATH}",
            connect_args={"check_same_thread": False},
        )
    return _video_engine


@contextmanager
def video_session() -> Generator[Session, None, None]:
    session = Session(video_engine(), expire_on_commit=False)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# VideoBase を外部から参照できるよう再エクスポート
__all__ = [
    "VIDEO_DB_PATH",
    "video_engine",
    "video_session",
    "VideoBase",
]
