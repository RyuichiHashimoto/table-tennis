"""動画ページに並べる YouTube の再生リストを PostgreSQL に保存する。"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, Integer, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from table_tennis_backend.common.postgresqldb import Base, get_engine


class DuplicatePlaylistError(ValueError):
    """同じ再生リストがすでに登録されている。"""


class VideoPlaylist(Base):
    """大会ごとの再生リスト。url は再生リスト ID から組み立て直した形で持つ。

    held_on の初期値は最初の動画の公開日。開催日と違うときは、利用者が画面で直す。
    """

    __tablename__ = "video_playlists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    url: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    held_on: Mapped[date | None] = mapped_column(Date)
    thumbnail_url: Mapped[str | None] = mapped_column(Text)
    # 動画の video_id・title・duration_sec の並び。まだ取得できていなければ NULL
    videos: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def fetch_playlists() -> list[dict[str, Any]]:
    """日付の新しい順に返す。日付が無いものは最後に、登録の新しい順で並べる。"""
    with Session(get_engine()) as session:
        playlists = (
            session.query(VideoPlaylist)
            .order_by(VideoPlaylist.held_on.desc().nulls_last(), VideoPlaylist.id.desc())
            .all()
        )
        return [_to_dict(playlist) for playlist in playlists]


def create_playlist(
    *, url: str, title: str, held_on: date | None, thumbnail_url: str | None, videos: list[dict[str, Any]] | None
) -> dict[str, Any]:
    """再生リストを登録する。"""
    with Session(get_engine()) as session:
        playlist = VideoPlaylist(url=url, title=title, held_on=held_on, thumbnail_url=thumbnail_url, videos=videos)
        session.add(playlist)
        _commit(session)
        return _to_dict(playlist)


def update_playlist(
    playlist_id: int,
    *,
    url: str,
    title: str,
    held_on: date | None,
    thumbnail_url: str | None,
    videos: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    """再生リストを書き換える。無ければ None。

    videos が None（取得の失敗）で URL が同じなら、保存済みの動画の一覧を残す。
    """
    with Session(get_engine()) as session:
        playlist = session.get(VideoPlaylist, playlist_id)
        if playlist is None:
            return None
        if videos is not None or playlist.url != url:
            playlist.videos = videos
        playlist.url = url
        playlist.title = title
        playlist.held_on = held_on
        playlist.thumbnail_url = thumbnail_url
        _commit(session)
        return _to_dict(playlist)


def fetch_playlist_url(playlist_id: int) -> str | None:
    """再生リストの URL を返す。無ければ None。"""
    with Session(get_engine()) as session:
        playlist = session.get(VideoPlaylist, playlist_id)
        return playlist.url if playlist else None


def update_playlist_videos(playlist_id: int, videos: list[dict[str, Any]]) -> dict[str, Any] | None:
    """動画の一覧だけを書き換える。無ければ None。"""
    with Session(get_engine()) as session:
        playlist = session.get(VideoPlaylist, playlist_id)
        if playlist is None:
            return None
        playlist.videos = videos
        session.commit()
        return _to_dict(playlist)


def delete_playlist(playlist_id: int) -> bool:
    """再生リストの登録を消す。YouTube 側には何もしない。無ければ False。"""
    with Session(get_engine()) as session:
        playlist = session.get(VideoPlaylist, playlist_id)
        if playlist is None:
            return False
        session.delete(playlist)
        session.commit()
        return True


def _commit(session: Session) -> None:
    # 利用者の入力で破られる制約は、url の重複だけ
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DuplicatePlaylistError("playlist already exists") from exc


def _to_dict(playlist: VideoPlaylist) -> dict[str, Any]:
    return {
        "id": playlist.id,
        "url": playlist.url,
        "title": playlist.title,
        "held_on": playlist.held_on.isoformat() if playlist.held_on else None,
        "thumbnail_url": playlist.thumbnail_url,
        "videos": playlist.videos,
    }
