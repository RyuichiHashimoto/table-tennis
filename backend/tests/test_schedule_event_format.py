import unittest
from datetime import datetime, timezone

from jobs.schedule.details import MAX_DETAIL_PAGES
from jobs.schedule.event_format import combine_formats, format_of_event, merge_formats, read_event_format, read_team_format
from jobs.schedule.extractor import _build_payload
from jobs.schedule.p4match import _list_format, fill_p4match_formats, parse_p4match_detail
from jobs.schedule.schemas import EventFormat, ExtractedEvent, ScheduleRecord, SourceDocument, StoredSchedule


class ReadEventFormatTest(unittest.TestCase):
    """実際の大会名と種目の欄を使ったテスト。"""

    def test_real_texts(self) -> None:
        cases = {
            "すいたんリーグ（団体戦） 卓球・団体戦（３ダブルス、男女不問・３〜６人）": (["team"], "DDD", "3〜6人", "open"),
            # 「DCC」は収集元の誤記。番号の付いた説明を使う
            "東淀川オープンDSS卓球大会 DCC(１番ダブルス・２番シングルス・３番シングルス）": (["team"], "DSS", "", "unknown"),
            "第17回池田二人団体 一般男子団体戦、一般女子団体戦(男女とも1チームは2名で構成)": (["team"], "", "2人", "men"),
            "第27回ミックスダブルス 池田市卓球協会（ミックスダブルスによる団体戦）": (["team"], "", "", "mixed"),
            "第4回 堺チームリーグ大会 男子の部・女子の部のチーム戦 1ﾁｰﾑ4～6人で編成。2D1Sで行う": (["team"], "2D1S", "4〜6人", "men"),
            "第168回クラス別単卓球大会 新日本スポーツ連盟（男女別単）": (["singles"], "", "", "men"),
            "市長杯ダブルス選手権卓球大会 男女別ダブルス及び、混合ダブルス": (["doubles"], "", "", "men"),
            "I2Uなんばカップ シングルス (混合シングルス)": (["singles"], "", "", "open"),
            "第5回 チームリーグ（レディース大会）": (["team"], "", "", "women"),
            "市協会大会・シングルス／ダブルス": (["singles", "doubles"], "", "", "unknown"),
            # 個人戦だけでは、シングルスかダブルスか分からない
            "春季連盟杯 個人戦（年齢別）": ([], "", "", "unknown"),
            "第44回 今西ファミリー杯": ([], "", "", "unknown"),
            "第27回 初打ち！3ゲームマッチ×6試合ランクフリー": ([], "", "", "unknown"),
            "団体戦 男性1名以上、女性1名以上": (["team"], "", "", "mixed"),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                found = read_event_format(text)
                self.assertEqual(
                    expected, (found.event_types, found.team_format, found.team_size, found.gender_rule)
                )

    def test_team_format(self) -> None:
        cases = {
            "ＷSＳ": "DSS", "1ダブルス2シングルス": "1D2S", "１Ｗ４Ｓ": "1D4S", "1W2S": "1D2S", "３Ｗ": "DDD",
            "5S": "5S", "スリーダブルス": "DDD", "2S1Dで行う": "2S1D",
            "第3回ダブルス大会": "", "第3ダブルス": "", "1シングルス": "", "NEWS": "", "SEIWA CUP": "", "": "",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(expected, read_team_format(text))


class CombineTest(unittest.TestCase):
    def test_one_open_section_is_enough_for_men(self) -> None:
        rules = lambda *names: combine_formats(EventFormat(gender_rule=name) for name in names).gender_rule  # noqa: E731
        self.assertEqual("men", rules("women", "mixed", "men"))
        self.assertEqual("mixed", rules("women", "mixed"))
        # 分からない種目が残るなら、男性が出られないとは決めない
        self.assertEqual("unknown", rules("women", "unknown"))
        self.assertEqual("unknown", rules())

    def test_merge_keeps_known_values_and_drops_team_values_from_individual_events(self) -> None:
        merged = merge_formats(
            EventFormat(event_types=["singles"]), EventFormat(event_types=["team"], team_format="DSS", gender_rule="men")
        )
        self.assertEqual(EventFormat(event_types=["singles"], gender_rule="men"), merged)

    def llm_event(self, **update: object) -> ExtractedEvent:
        values = dict(
            external_id=None, title="VICTAS杯", kind="tournament", starts_at=datetime(2027, 2, 14, tzinfo=timezone.utc),
            entry_deadline=None, venue="", competition="", detail_url=None, status="scheduled", evidence="",
            confidence=1.0, event_types=["team"],
        )
        return ExtractedEvent(**{**values, **update})

    def test_normalizes_llm_values(self) -> None:
        found = format_of_event(self.llm_event(team_format="WSS", team_size="4～6名"))
        self.assertEqual(("DSS", "4〜6人"), (found.team_format, found.team_size))
        self.assertEqual("3人", format_of_event(self.llm_event(team_size="３人")).team_size)

    def test_quoted_text_overrides_guessed_order_and_inner_matches(self) -> None:
        guessed = self.llm_event(
            event_types=["doubles", "singles", "team"], team_format="DSS",
            evidence="1月17日(日) ｜ 東スポ ｜ 男女リーグ ／ 試合形式は、１ダブルス２シングルスです。",
        )
        found = format_of_event(guessed)
        self.assertEqual((["team"], "1D2S"), (found.event_types, found.team_format))
        # 形式が引用されていなければ、複数の種目を行う大会としてそのまま使う
        both = self.llm_event(event_types=["doubles", "singles"], evidence="種目 ダブルス戦 男子、女子・シングルス戦 男子、女子")
        self.assertEqual(["singles", "doubles"], format_of_event(both).event_types)

    def test_llm_schema_requires_all_properties(self) -> None:
        """Structured Outputs の strict は、任意の項目と既定値を受け付けない。"""
        document = SourceDocument(
            source_url="https://example.com/", content_type="text/html", kind="html", text="a",
            fetched_at=datetime.now(timezone.utc),
        )
        schema = _build_payload(document, "a", "model")["text"]["format"]["schema"]
        event = schema["$defs"]["ExtractedEvent"]
        self.assertEqual(sorted(event["properties"]), sorted(event["required"]))
        self.assertIn("event_types", event["required"])
        self.assertNotIn("default", str(event))


DETAIL = "大会\n種目\n種目1\n種目\n{type}\n試合方法\n5\nゲームマッチ\n性別\n{gender}\nランク\n制限無し"


class P4matchFormatTest(unittest.TestCase):
    def test_list_labels(self) -> None:
        cases = {
            "混S": (["singles"], "open"), "女S": (["singles"], "women"), "混W": (["doubles"], "unknown"),
            "混P": (["team"], "unknown"), "": ([], "unknown"), "新種目": ([], "unknown"),
        }
        for label, expected in cases.items():
            with self.subTest(label=label):
                found = _list_format(label)
                self.assertEqual(expected, (found.event_types, found.gender_rule))

    def test_detail(self) -> None:
        cases = {
            ("個人戦", "男女混合"): (["singles"], "open"),
            ("ペアマッチ", "男女混合"): (["team"], "unknown"),
            ("ダブルス", "男性"): (["doubles"], "men"),
        }
        for (event_type, gender), expected in cases.items():
            with self.subTest(event_type=event_type):
                found = parse_p4match_detail(DETAIL.format(type=event_type, gender=gender))
                self.assertEqual(expected, (found.event_types, found.gender_rule))
        with self.assertRaises(ValueError):
            parse_p4match_detail("メンテナンス中")

    def record(self, number: int, **update: object) -> ScheduleRecord:
        values = dict(
            external_id=f"p4match-{number}", title="大会", starts_at=datetime(2027, 1, 1, number, tzinfo=timezone.utc),
            entry_deadline=None, venue="", competition="P4match", source_url=f"https://p4match.com/{number}",
        )
        return ScheduleRecord(**{**values, **update})

    def test_reads_only_unknown_pages_up_to_limit(self) -> None:
        read: list[str] = []
        sleeps: list[float] = []

        def fetch(url: str) -> str:
            read.append(url)
            if url.endswith("/3"):
                raise RuntimeError("404")
            return DETAIL.format(type="個人戦", gender="男女混合")

        records = [self.record(number) for number in range(1, MAX_DETAIL_PAGES + 4)]
        records[0] = self.record(1, event_types=["singles"], gender_rule="open")
        stored = StoredSchedule(
            external_id="p4match-2", title="大会", starts_at=records[1].starts_at, event_types=["singles"], gender_rule="open"
        )
        filled, errors = fill_p4match_formats(records, [stored], fetch, sleep=sleeps.append)
        self.assertEqual([f"https://p4match.com/{number}" for number in range(3, 3 + MAX_DETAIL_PAGES)], read)
        self.assertEqual([5] * MAX_DETAIL_PAGES, sleeps)
        self.assertEqual(["https://p4match.com/3: 404"], errors)
        self.assertEqual(len(records), len(filled))
        unknown = [item.external_id for item in filled if item.lacks_format]
        self.assertEqual(["p4match-3", f"p4match-{MAX_DETAIL_PAGES + 3}"], unknown)


if __name__ == "__main__":
    unittest.main()
