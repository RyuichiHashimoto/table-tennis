"""起動時に PostgreSQL のスキーマを最新の版へ進める。

backend の起動前に `python -m table_tennis_backend.common.migrate` で実行する。

Alembic を入れる前から使っている DB には、版の記録（alembic_version）が無い。
その場合は、0001 にあるテーブルとカラムがすべてそろっていることを確かめてから
「0001 は適用済み」の印を付け、残りの版を適用する。そろっていなければ何もせずに止める。
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Mapping
from enum import Enum
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect
from sqlalchemy.engine import Connection

from table_tennis_backend.common.postgresqldb import get_engine


MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
BASELINE_REVISION = "0001"
HEAD_REVISION = "head"

logger = logging.getLogger(__name__)


class MigrationAction(Enum):
    """起動時に行う処理。"""

    UPGRADE = "upgrade"  # 記録どおりに未適用の版を実行する（新しい DB なら全部）
    STAMP_BASELINE_THEN_UPGRADE = "stamp_baseline_then_upgrade"  # 既存の DB に 0001 の印を付けてから進める


class BaselineMismatchError(RuntimeError):
    """記録の無い既存の DB が、0001 のテーブルとカラムを満たしていないことを表す。"""


def decide_action(
    current_revision: str | None,
    existing_columns: Mapping[str, set[str]],
    baseline_columns: Mapping[str, frozenset[str]],
) -> MigrationAction:
    """DB の状態から、起動時に行う処理を決める。

    existing_columns には、DB にある 0001 のテーブルについて {テーブル名: カラム名の集合} を渡す。
    """
    if current_revision is not None:
        return MigrationAction.UPGRADE
    if not existing_columns:
        return MigrationAction.UPGRADE

    missing: dict[str, list[str]] = {}
    for table, columns in baseline_columns.items():
        lacking = sorted(columns - existing_columns.get(table, set()))
        if lacking:
            missing[table] = lacking
    if missing:
        details = "; ".join(f"{table}: {', '.join(columns)}" for table, columns in sorted(missing.items()))
        raise BaselineMismatchError(
            "版の記録が無い既存の DB ですが、0001 のテーブルまたはカラムが足りません。"
            f"自動では移行しません。足りないもの: {details}"
        )
    return MigrationAction.STAMP_BASELINE_THEN_UPGRADE


def run_migrations() -> MigrationAction:
    """DB を最新の版へ進め、行った処理を返す。全体を 1 つのトランザクションで行う。"""
    with get_engine().begin() as connection:
        config = _alembic_config(connection)
        baseline_columns = _baseline_columns(config)
        current_revision = MigrationContext.configure(connection).get_current_revision()
        action = decide_action(current_revision, _existing_columns(connection, baseline_columns), baseline_columns)

        if action is MigrationAction.STAMP_BASELINE_THEN_UPGRADE:
            logger.info("Alembic 導入前の DB です。%s を適用済みとして記録します", BASELINE_REVISION)
            command.stamp(config, BASELINE_REVISION)
        command.upgrade(config, HEAD_REVISION)
    return action


def _alembic_config(connection: Connection) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["connection"] = connection
    return config


def _baseline_columns(config: Config) -> Mapping[str, frozenset[str]]:
    revision = ScriptDirectory.from_config(config).get_revision(BASELINE_REVISION)
    if revision is None:
        raise RuntimeError(f"版 {BASELINE_REVISION} が見つかりません")
    return revision.module.BASELINE_COLUMNS


def _existing_columns(connection: Connection, baseline_columns: Mapping[str, frozenset[str]]) -> dict[str, set[str]]:
    """DB にある 0001 のテーブルについて、カラム名の一覧を返す。"""
    inspector = inspect(connection)
    present = set(inspector.get_table_names())
    return {
        table: {column["name"] for column in inspector.get_columns(table)}
        for table in baseline_columns
        if table in present
    }


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        action = run_migrations()
    except BaselineMismatchError as exc:
        logger.error("%s", exc)
        return 1
    except Exception:
        logger.exception("DB の版の適用に失敗しました")
        return 1
    logger.info("DB の版の適用が完了しました（%s）", action.value)
    return 0


if __name__ == "__main__":
    sys.exit(main())
