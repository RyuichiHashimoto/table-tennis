"""Alembic の実行環境。接続先は common/postgresqldb.py の設定を使う。"""

from __future__ import annotations

from alembic import context
from sqlalchemy.engine import Connection

from table_tennis_backend.common.postgresqldb import Base, get_engine

# autogenerate でモデルを比べられるよう、全モデルを Base.metadata に登録する
import table_tennis_backend.match.models  # noqa: E402,F401
import table_tennis_backend.schedule.store  # noqa: E402,F401
import table_tennis_backend.video.playlist_store  # noqa: E402,F401
import table_tennis_backend.video.store  # noqa: E402,F401

target_metadata = Base.metadata


def _run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """DB に接続して版を適用する。起動時の処理から接続を渡されたら、それを使う。"""
    connection = context.config.attributes.get("connection")
    if connection is not None:
        _run_migrations(connection)
        return
    with get_engine().connect() as new_connection:
        _run_migrations(new_connection)


if context.is_offline_mode():
    raise RuntimeError("offline mode (SQL の書き出し) には対応していません")
run_migrations_online()
