"""画面からのデータ読み込みの受付履歴のテーブルを追加する

同じ URL や全体での連続した取得を断るために使う。参照サイトを削除して登録し直しても
制限が消えないよう、schedule_sources とは別に URL ごとに持つ。

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "schedule_fetch_requests"


def upgrade() -> None:
    op.create_table(
        TABLE_NAME,
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("url"),
    )


def downgrade() -> None:
    op.drop_table(TABLE_NAME)
