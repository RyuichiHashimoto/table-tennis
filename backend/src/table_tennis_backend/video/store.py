"""ダウンロード済み動画のメタデータを PostgreSQL に保存する。"""

import json
from datetime import datetime

import pandas as pd
from sqlalchemy import Integer, Text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from table_tennis_backend.common.postgresqldb import Base, get_engine


class DownloadedVideo(Base):
    """ダウンロード済み動画。動画解析ジョブが、同じ動画を2回ダウンロードしないために使う。

    日時は SQLite から移したときの形式（ISO 8601 の文字列）のまま持つ。
    """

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


def upsert_downloaded_video(
    *,
    source_url: str,
    local_path: str,
    video_id: str | None = None,
    title: str | None = None,
    uploader: str | None = None,
    duration: int | None = None,
) -> None:
    """ダウンロード済み動画のメタデータを登録または更新する。"""
    now = datetime.now().isoformat(timespec="seconds")
    stmt = insert(DownloadedVideo).values(
        video_id=video_id,
        title=title,
        source_url=source_url,
        local_path=local_path,
        uploader=uploader,
        duration=duration,
        downloaded_at=now,
    ).on_conflict_do_update(
        index_elements=["local_path"],
        set_={
            "video_id": video_id,
            "title": title,
            "source_url": source_url,
            "uploader": uploader,
            "duration": duration,
            "downloaded_at": now,
        },
    )
    with Session(get_engine()) as session:
        session.execute(stmt)
        session.commit()


def fetch_downloaded_videos() -> pd.DataFrame:
    """ダウンロード済み動画の一覧を取得する。"""
    with Session(get_engine()) as session:
        videos = (
            session.query(DownloadedVideo)
            .order_by(DownloadedVideo.downloaded_at.desc(), DownloadedVideo.id.desc())
            .all()
        )
    records = [
        {
            "id": v.id,
            "video_id": v.video_id,
            "title": v.title,
            "source_url": v.source_url,
            "local_path": v.local_path,
            "uploader": v.uploader,
            "duration": v.duration,
            "downloaded_at": v.downloaded_at,
            "match_segments_json": v.match_segments_json,
            "match_segments_updated_at": v.match_segments_updated_at,
        }
        for v in videos
    ]
    return pd.DataFrame(records)


def fetch_downloaded_video_by_source_url(source_url: str) -> pd.DataFrame:
    """元 URL に対応するダウンロード済み動画を取得する。"""
    with Session(get_engine()) as session:
        videos = (
            session.query(DownloadedVideo)
            .filter_by(source_url=source_url)
            .order_by(DownloadedVideo.downloaded_at.desc(), DownloadedVideo.id.desc())
            .limit(1)
            .all()
        )
    records = [
        {
            "id": v.id,
            "video_id": v.video_id,
            "title": v.title,
            "source_url": v.source_url,
            "local_path": v.local_path,
            "uploader": v.uploader,
            "duration": v.duration,
            "downloaded_at": v.downloaded_at,
            "match_segments_json": v.match_segments_json,
            "match_segments_updated_at": v.match_segments_updated_at,
        }
        for v in videos
    ]
    return pd.DataFrame(records)


def update_downloaded_video_segments(local_path: str, segments: list[dict]) -> None:
    """動画に紐づく試合区間情報を保存する。"""
    now = datetime.now().isoformat(timespec="seconds")
    with Session(get_engine()) as session:
        obj = session.query(DownloadedVideo).filter_by(local_path=local_path).one_or_none()
        if obj:
            obj.match_segments_json = json.dumps(segments, ensure_ascii=False)
            obj.match_segments_updated_at = now
            session.commit()
