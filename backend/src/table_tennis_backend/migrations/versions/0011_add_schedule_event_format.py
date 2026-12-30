"""大会の種目・団体戦の形式・人数・男女の条件を持てるようにする

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "scheduled_matches"


def upgrade() -> None:
    # 既存の大会は不明として始め、次の収集で埋める
    op.add_column(
        TABLE_NAME,
        sa.Column("event_types", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
    )
    op.add_column(TABLE_NAME, sa.Column("team_format", sa.Text(), server_default="", nullable=False))
    op.add_column(TABLE_NAME, sa.Column("team_size", sa.Text(), server_default="", nullable=False))
    op.add_column(TABLE_NAME, sa.Column("gender_rule", sa.Text(), server_default="unknown", nullable=False))


def downgrade() -> None:
    for name in ("gender_rule", "team_size", "team_format", "event_types"):
        op.drop_column(TABLE_NAME, name)
