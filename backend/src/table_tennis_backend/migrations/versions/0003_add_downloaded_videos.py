"""ダウンロード済み動画のテーブルを追加する（動画用 SQLite の tt_analyzer.db から移す）

既存の SQLite の記録は、この版では写さない。
python -m table_tennis_backend.video.import_sqlite で写す。

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "downloaded_videos",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("video_id", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("local_path", sa.Text(), nullable=False),
        sa.Column("uploader", sa.Text(), nullable=True),
        sa.Column("duration", sa.Integer(), nullable=True),
        sa.Column("downloaded_at", sa.Text(), nullable=False),
        sa.Column("match_segments_json", sa.Text(), nullable=True),
        sa.Column("match_segments_updated_at", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("local_path"),
    )


def downgrade() -> None:
    op.drop_table("downloaded_videos")
