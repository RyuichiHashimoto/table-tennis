"""0.2.0 時点の PostgreSQL のスキーマ（Alembic 導入前に create_all と ALTER TABLE で作っていたもの）

Alembic を入れる前から使っている DB（開発用・公開用）には、この版を実行せず
「適用済み」の印だけを付ける（common/migrate.py が起動時に自動で判定する）。
判定には BASELINE_COLUMNS を使う。

Revision ID: 0001
Revises:
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _table_definitions() -> list[tuple[str, list[sa.SchemaItem]]]:
    """この版で作るテーブル。呼ぶたびに新しいカラムを作る（カラムは 1 つのテーブルにしか付けられないため）。"""
    return [
        ("matches", [
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="試合の内部ID。"),
            sa.Column("uuid", sa.Text(), nullable=False, comment="外部参照用の試合UUID。"),
            sa.Column("title", sa.Text(), nullable=False, comment="試合タイトル。"),
            sa.Column("initial_server", sa.Text(), server_default="me", nullable=False, comment="第1セット開始時のサーバー。me/op。"),
            sa.Column("my_player_name", sa.Text(), server_default="自分", nullable=False, comment="自分側の選手名。"),
            sa.Column("opponent_player_name", sa.Text(), server_default="相手", nullable=False, comment="相手側の選手名。"),
            sa.Column("venue", sa.Text(), server_default="", nullable=False, comment="試合会場。"),
            sa.Column("event_type", sa.Text(), server_default="シングルス", nullable=False, comment="種目。"),
            sa.Column("memo", sa.Text(), server_default="", nullable=False, comment="試合の振り返りメモ。"),
            sa.Column("best_of", sa.Integer(), server_default="5", nullable=False, comment="最大ゲーム数。5または7。"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False, comment="作成日時。"),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False, comment="最終更新日時。"),
            sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False, comment="論理削除済みかどうか。"),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True, comment="論理削除した日時。未削除ならNULL。"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("uuid"),
        ]),
        ("scheduled_matches", [
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("provider_url", sa.Text(), nullable=False),
            sa.Column("external_id", sa.Text(), nullable=False),
            sa.Column("title", sa.Text(), nullable=False),
            sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("venue", sa.Text(), server_default="", nullable=False),
            sa.Column("competition", sa.Text(), server_default="", nullable=False),
            sa.Column("source_url", sa.Text(), nullable=False),
            sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("provider_url", "external_id"),
        ]),
        ("tag_definitions", [
            sa.Column("id", sa.Integer(), nullable=False, comment="タグ定義の内部ID。"),
            sa.Column("tag", sa.Text(), nullable=False, comment="画面に表示するタグ名。例: サーブミス。"),
            sa.Column("player_side", sa.Text(), nullable=False, comment="タグの対象選手。me/op/both。"),
            sa.Column("phase", sa.Text(), nullable=False, comment="タグが属する局面。serve/receive/rally。"),
            sa.Column("shot_type", sa.Text(), nullable=False, comment="タグの結果種別。miss/point/any。"),
            sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="論理削除済みかどうか。"),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True, comment="論理削除した日時。未削除ならNULL。"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False, comment="作成日時。"),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False, comment="最終更新日時。"),
            sa.PrimaryKeyConstraint("id"),
        ]),
        ("input_state", [
            sa.Column("match_id", sa.Integer(), nullable=False, comment="入力状態を保存する対象試合ID。"),
            sa.Column("state_json", sa.Text(), nullable=False, comment="試合入力画面の状態をJSON文字列として保存したもの。"),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False, comment="最終保存日時。"),
            sa.ForeignKeyConstraint(["match_id"], ["matches.id"]),
            sa.PrimaryKeyConstraint("match_id"),
        ]),
        ("point_move_history", [
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="修正履歴の内部ID。"),
            sa.Column("operation_uuid", sa.Text(), nullable=False, comment="二重実行防止用の操作UUID。"),
            sa.Column("match_id", sa.Integer(), nullable=False, comment="対象試合ID。"),
            sa.Column("source_set_no", sa.Integer(), nullable=False, comment="修正元セット番号。"),
            sa.Column("target_set_no", sa.Integer(), nullable=False, comment="修正先セット番号。"),
            sa.Column("changes_json", sa.Text(), nullable=False, comment="移動ポイントの修正前後状態。"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False, comment="修正日時。"),
            sa.Column("undone_at", sa.DateTime(timezone=True), nullable=True, comment="取り消し日時。"),
            sa.ForeignKeyConstraint(["match_id"], ["matches.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("operation_uuid"),
        ]),
        ("points", [
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="ポイント記録の内部ID。"),
            sa.Column("uuid", sa.Text(), nullable=False, comment="外部参照用のポイントUUID。"),
            sa.Column("match_id", sa.Integer(), nullable=False, comment="所属する試合ID。"),
            sa.Column("set_no", sa.Integer(), nullable=False, comment="セット番号"),
            sa.Column("server", sa.Text(), nullable=False, comment="このポイントのサーバー。me/op。"),
            sa.Column("point_winner", sa.Text(), nullable=False, comment="得点者。me/op。"),
            sa.Column("sort_order", sa.Float(), nullable=False, comment="試合内での表示順。並び替えに使う。"),
            sa.Column("starred", sa.Boolean(), server_default="false", nullable=False, comment="重要ポイントとして星付きかどうか。"),
            sa.Column("result_tag", sa.Text(), nullable=True, comment="結果タグ。複数タグはJSON文字列で保持。"),
            sa.Column("t_start", sa.Float(), nullable=True, comment="動画内のポイント開始秒。"),
            sa.Column("t_end", sa.Float(), nullable=True, comment="動画内のポイント終了秒。"),
            sa.Column("serve_type", sa.Text(), nullable=True, comment="サーブ種別。未入力ならNULL。"),
            sa.Column("receive_type", sa.Text(), nullable=False, comment="レシーブ種別。"),
            sa.Column("my_3rd", sa.Text(), nullable=True, comment="自分の3球目の内容。該当なしならNULL。"),
            sa.Column("my_3rd_result", sa.Text(), nullable=True, comment="自分の3球目の結果。該当なしならNULL。"),
            sa.Column("rally_len_bucket", sa.Text(), nullable=False, comment="ラリー長の区分。"),
            sa.Column("end_reason", sa.Text(), nullable=False, comment="ポイント終了理由。"),
            sa.Column("end_side", sa.Text(), nullable=False, comment="ポイント終了時の打球側または終了位置。"),
            sa.Column("note", sa.Text(), nullable=True, comment="任意メモ。"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False, comment="作成日時。"),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False, comment="最終更新日時。"),
            sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False, comment="論理削除済みかどうか。"),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True, comment="論理削除した日時。未削除ならNULL。"),
            sa.ForeignKeyConstraint(["match_id"], ["matches.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("uuid"),
        ]),
    ]


# 既存の DB をこの版と同じとみなす条件: 次のテーブルとカラムがすべてあること
# （型・制約・索引・コメントの違いと、余分なテーブル・カラムは問わない）
BASELINE_COLUMNS: dict[str, frozenset[str]] = {
    name: frozenset(item.name for item in items if isinstance(item, sa.Column))
    for name, items in _table_definitions()
}


def upgrade() -> None:
    for name, items in _table_definitions():
        op.create_table(name, *items)
    op.create_index(op.f("ix_scheduled_matches_starts_at"), "scheduled_matches", ["starts_at"], unique=False)
    op.create_index(op.f("ix_point_move_history_match_id"), "point_move_history", ["match_id"], unique=False)
    op.create_index(op.f("ix_points_match_id"), "points", ["match_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_points_match_id"), table_name="points")
    op.drop_table("points")
    op.drop_index(op.f("ix_point_move_history_match_id"), table_name="point_move_history")
    op.drop_table("point_move_history")
    op.drop_table("input_state")
    op.drop_table("tag_definitions")
    op.drop_index(op.f("ix_scheduled_matches_starts_at"), table_name="scheduled_matches")
    op.drop_table("scheduled_matches")
    op.drop_table("matches")
