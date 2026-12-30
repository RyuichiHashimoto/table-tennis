"""再生リストに入っている動画の一覧を保存できるようにする

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 登録済みの再生リストは NULL（未取得）で始め、画面の「動画を更新」で埋める
    op.add_column("video_playlists", sa.Column("videos", postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column("video_playlists", "videos")
