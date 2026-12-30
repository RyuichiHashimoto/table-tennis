"""開発用 DB の有効な参照サイトを、一覧ファイルの書式で標準出力へ書き出す（scripts/release.sh から使う）。"""

from __future__ import annotations

import sys

from jobs.schedule.approved_sources import ApprovedSourcesError, dump_approved_sources
from table_tennis_backend.schedule.store import fetch_schedule_sources


def main() -> int:
    try:
        sys.stdout.write(dump_approved_sources(fetch_schedule_sources()))
    except ApprovedSourcesError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
