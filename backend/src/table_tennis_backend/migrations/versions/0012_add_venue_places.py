"""会場の Google の場所の番号（place_id）と緯度経度を持てるようにする

place_id は無期限に保存できるが、緯度経度は Google の規約で 30 日までしか保存できない。
そのため place_id を正とし、緯度経度は取得日時を付けて一時的に持つ。

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "venue_places"


def upgrade() -> None:
    op.create_table(
        TABLE_NAME,
        sa.Column("prefecture", sa.Text(), nullable=False),
        sa.Column("city", sa.Text(), nullable=False),
        sa.Column("venue", sa.Text(), nullable=False),
        sa.Column("place_id", sa.Text(), server_default="", nullable=False),
        sa.Column("searched_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("latitude", sa.Double(), nullable=True),
        sa.Column("longitude", sa.Double(), nullable=True),
        sa.Column("located_place_id", sa.Text(), server_default="", nullable=False),
        sa.Column("located_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("prefecture", "city", "venue"),
    )


def downgrade() -> None:
    op.drop_table(TABLE_NAME)
