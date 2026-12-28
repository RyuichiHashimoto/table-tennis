"""大会日程に非表示のカラムを追加する

NULL は未設定（表示する）、true は非表示、false は画面で表示に戻したもの。
false の行は、収集ジョブが大会以外と判定しても非表示にしない。

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-28
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "scheduled_matches"
COLUMN_NAME = "hidden"


def upgrade() -> None:
    op.add_column(TABLE_NAME, sa.Column(COLUMN_NAME, sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column(TABLE_NAME, COLUMN_NAME)
