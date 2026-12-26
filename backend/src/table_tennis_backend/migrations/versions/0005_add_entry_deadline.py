"""大会日程に申込締切日のカラムを追加する

締切日が分からない大会は NULL とする。保存済みの行は、次に収集ジョブが取得したときに値が入る。

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-27
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "scheduled_matches"
COLUMN_NAME = "entry_deadline"


def upgrade() -> None:
    op.add_column(TABLE_NAME, sa.Column(COLUMN_NAME, sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column(TABLE_NAME, COLUMN_NAME)
