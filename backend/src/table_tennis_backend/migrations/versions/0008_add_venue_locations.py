"""会場の所在地（都道府県・市区町村）を持てるようにする

scheduled_matches.prefecture は収集元に書かれている都道府県、
schedule_venues は Web 検索で調べた会場の所在地。

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "schedule_venues"


def upgrade() -> None:
    op.add_column("scheduled_matches", sa.Column("prefecture", sa.Text(), server_default="", nullable=False))
    op.create_table(
        TABLE_NAME,
        sa.Column("provider_url", sa.Text(), nullable=False),
        sa.Column("venue", sa.Text(), nullable=False),
        sa.Column("known_prefecture", sa.Text(), nullable=False),
        sa.Column("prefecture", sa.Text(), server_default="", nullable=False),
        sa.Column("city", sa.Text(), server_default="", nullable=False),
        sa.Column("evidence_url", sa.Text(), server_default="", nullable=False),
        sa.Column("looked_up_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("provider_url", "venue", "known_prefecture"),
    )


def downgrade() -> None:
    op.drop_table(TABLE_NAME)
    op.drop_column("scheduled_matches", "prefecture")
