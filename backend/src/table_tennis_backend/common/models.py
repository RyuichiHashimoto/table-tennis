"""SQLAlchemy ORM モデル定義（動画用 SQLite の tt_analyzer.db）。"""

from sqlalchemy import Integer, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class VideoBase(DeclarativeBase):
    """tt_analyzer.db 用ベースクラス。"""


class DownloadedVideo(VideoBase):
    __tablename__ = "downloaded_videos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    video_id: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    local_path: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    uploader: Mapped[str | None] = mapped_column(Text)
    duration: Mapped[int | None] = mapped_column(Integer)
    downloaded_at: Mapped[str] = mapped_column(Text, nullable=False)
    match_segments_json: Mapped[str | None] = mapped_column(Text)
    match_segments_updated_at: Mapped[str | None] = mapped_column(Text)
