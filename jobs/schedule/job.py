"""大会日程の日次ジョブを起動するコマンド。"""

from __future__ import annotations

import argparse
import logging
import sys

from jobs.schedule.service import run_schedule_import


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    """コマンドライン引数を解析する。"""
    parser = argparse.ArgumentParser(description="卓球大会日程を収集してDBへ保存します")
    parser.add_argument("--mode", choices=("url", "agent"), help="収集モード。未指定時は環境変数を使用")
    parser.add_argument("--url", action="append", dest="source_urls", help="URL指定モードの収集元URL（複数指定可）")
    parser.add_argument("--prompt", help="エージェントモードへ渡す検索指示")
    parser.add_argument(
        "--allowed-domain",
        action="append",
        dest="allowed_domains",
        help="エージェント検索を許可するドメイン（複数指定可）",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """日程収集を実行し、機械可読な結果を標準出力へ表示する。"""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        args = _parse_args(argv)
        summary = run_schedule_import(
            args.source_urls,
            mode=args.mode,
            prompt=args.prompt,
            allowed_domains=args.allowed_domains,
        )
    except Exception:
        logging.exception("大会日程ジョブの起動に失敗しました")
        return 1

    print(summary.model_dump_json(indent=2))
    if not summary.succeeded:
        logging.error("一部の収集元で大会日程の取得に失敗しました")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
