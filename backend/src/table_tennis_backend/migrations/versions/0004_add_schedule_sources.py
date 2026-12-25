"""大会日程の参照サイト（収集元）のテーブルを追加し、初期値を入れる

収集元はこれまで環境変数 SCHEDULE_SOURCE_URLS で指定していた。この版からは設定画面で登録し、
DB に保存する。初期値として、2026-12 時点で公開用 PC の SCHEDULE_SOURCE_URLS に設定していた
6 件を、有効な参照サイトとして登録する（環境変数は読まない）。

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "schedule_sources"

# 初期値: (URL, サイト名, 対象地域)。2026-12 時点で公開用 PC の SCHEDULE_SOURCE_URLS に設定していたもの
INITIAL_SOURCES: list[tuple[str, str, str]] = [
    ("https://i2unet.com/event/osaka?hl=ja", "i2unet 大阪のイベント", "大阪府"),
    ("https://sakai.h-osaka.jp/101.php", "堺市", "大阪府"),
    ("https://three-star-llc.com/collections/osaka", "three-star 大阪", "大阪府"),
    ("https://www.city.minoh.lg.jp/sports/news/documents/r8aki_04takkyu_youkou.pdf", "箕面市 秋季卓球大会要項", "大阪府"),
    ("https://p4match.com/game/game_list.php?mode=legacy&kind=1", "P4match（大阪・京都）", "大阪府・京都府"),
    ("https://sites.google.com/view/higashiyodogawa-tta2/%E8%A9%A6%E5%90%88%E5%86%85%E5%AE%B9", "東淀川卓球協会", "大阪府"),
]


def initial_rows() -> list[dict[str, object]]:
    """初期値として登録する行を作る。"""
    return [
        {"name": name, "url": url, "region": region, "enabled": True, "memo": "初期値（2026-12 時点の収集元）"}
        for url, name, region in INITIAL_SOURCES
    ]


def upgrade() -> None:
    table = op.create_table(
        TABLE_NAME,
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("region", sa.Text(), server_default="", nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("memo", sa.Text(), server_default="", nullable=False),
        sa.Column("last_fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_status", sa.Text(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_imported", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("url"),
    )
    op.bulk_insert(table, initial_rows())


def downgrade() -> None:
    op.drop_table(TABLE_NAME)
