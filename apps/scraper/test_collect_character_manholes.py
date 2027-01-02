import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = Path(__file__).with_name("collect_character_manholes.py")
SPEC = importlib.util.spec_from_file_location("collect_character_manholes", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"Could not load {MODULE_PATH}")
collector = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(collector)


class CharacterManholeCollectorTests(unittest.TestCase):
    def test_aichi_ndjson_is_loaded_as_manual_source(self):
        records = collector.collect_ndjson(
            {"path": "dataset/aichi_character_manholes.ndjson"}
        )

        self.assertEqual(len(records), 15)
        self.assertEqual(
            {record["work"] for record in records},
            {"東海オンエア", "アイドルマスター シンデレラガールズ"},
        )

    def test_marker_style_is_added_from_work(self):
        record = collector.apply_marker_style({"work": "東海オンエア"})

        self.assertEqual(record["marker_label"], "東")
        self.assertEqual(record["marker_color"], "#14b8a6")

    def test_new_idolmaster_brands_have_marker_styles(self):
        for work in ("アイドルマスター SideM", "学園アイドルマスター"):
            with self.subTest(work=work):
                record = collector.apply_marker_style({"work": work})
                self.assertEqual(record["marker_label"], "ア")
                self.assertEqual(record["marker_color"], "#f97316")

    def test_manual_marker_style_is_preserved(self):
        record = collector.apply_marker_style(
            {
                "work": "東海オンエア",
                "marker_label": "岡",
                "marker_color": "#123456",
            }
        )

        self.assertEqual(record["marker_label"], "岡")
        self.assertEqual(record["marker_color"], "#123456")

    def test_generated_dataset_contains_aichi_and_marker_styles(self):
        records = [
            json.loads(line)
            for line in (ROOT / "docs/character_manholes.ndjson")
            .read_text(encoding="utf-8")
            .splitlines()
            if line
        ]

        self.assertEqual(len(records), 166)
        self.assertEqual(
            len([record for record in records if record["work"] == "ちびまる子ちゃん"]),
            10,
        )
        self.assertEqual(
            len([record for record in records if record["work"] == "シナモロール"]),
            8,
        )
        self.assertEqual(
            len([record for record in records if record["work"] == "頭文字D"]),
            7,
        )
        self.assertEqual(
            len([record for record in records if record["work"] == "邪神ちゃんドロップキック"]),
            1,
        )
        self.assertEqual(
            len([record for record in records if record["work"] == "成瀬は天下を取りにいく"]),
            2,
        )
        self.assertEqual(
            len([record for record in records if record["work"] == "初音ミク"]),
            5,
        )
        self.assertEqual(
            len([record for record in records if record["work"] == "ブラック・ジャック"]),
            6,
        )
        self.assertEqual(
            len([record for record in records if record["work"] == "ケロロ軍曹"]),
            3,
        )
        self.assertEqual(
            {record["city"] for record in records if record["work"] == "新世紀エヴァンゲリオン"},
            {"大垣市", "所沢市"},
        )
        yowapeda = [record for record in records if record["work"] == "弱虫ペダル"]
        self.assertEqual(len([r for r in yowapeda if r["city"] == "長崎市"]), 27)
        self.assertEqual(len([r for r in yowapeda if r["city"] == "つくば市"]), 7)
        self.assertEqual(
            len([record for record in records if record["prefecture"] == "愛知県"]),
            15,
        )
        self.assertTrue(all(record.get("marker_label") for record in records))
        self.assertTrue(all(record.get("marker_color") for record in records))

    def test_place_paren_uses_last_parentheses_as_character(self):
        parts = collector.split_name("平和公園（長崎市営陸上競技場内）（荒北靖友）", "place_paren")
        self.assertEqual(parts["character"], "荒北靖友")
        self.assertEqual(parts["landmark"], "平和公園（長崎市営陸上競技場内）")
        parts = collector.split_name("出島周辺（今泉俊輔）", "place_paren")
        self.assertEqual((parts["character"], parts["landmark"]), ("今泉俊輔", "出島周辺"))

    def test_first_seen_survives_regeneration(self):
        """再生成で first_seen が書き換わると全レコードが差分になる。"""
        existing = {"zls-1": {"id": "zls-1", "address": "佐賀県佐賀市唐人二丁目",
                              "first_seen": "2026-07-05T06:05:21Z",
                              "last_updated": "2026-07-05T06:05:21Z"}}
        fresh = [{"id": "zls-1", "address": "佐賀県佐賀市唐人二丁目",
                  "first_seen": "2026-07-20T00:00:00Z",
                  "last_updated": "2026-07-20T00:00:00Z"}]

        merged = collector.merge_with_existing(fresh, existing)

        self.assertEqual(merged[0]["first_seen"], "2026-07-05T06:05:21Z")

    def test_unchanged_record_keeps_last_updated(self):
        """中身が変わっていない再実行は差分ゼロであるべき。"""
        existing = {"zls-1": {"id": "zls-1", "city": "佐賀市",
                              "first_seen": "2026-07-05T06:05:21Z",
                              "last_updated": "2026-07-05T06:05:21Z"}}
        fresh = [{"id": "zls-1", "city": "佐賀市",
                  "first_seen": "2026-07-20T00:00:00Z",
                  "last_updated": "2026-07-20T00:00:00Z"}]

        merged = collector.merge_with_existing(fresh, existing)

        self.assertEqual(merged[0], existing["zls-1"])

    def test_changed_record_bumps_last_updated(self):
        existing = {"zls-1": {"id": "zls-1", "city": "佐賀市",
                              "first_seen": "2026-07-05T06:05:21Z",
                              "last_updated": "2026-07-05T06:05:21Z"}}
        fresh = [{"id": "zls-1", "city": "鹿嶋市",
                  "first_seen": "2026-07-20T00:00:00Z",
                  "last_updated": "2026-07-20T00:00:00Z"}]

        merged = collector.merge_with_existing(fresh, existing)

        self.assertEqual(merged[0]["city"], "鹿嶋市")
        self.assertEqual(merged[0]["last_updated"], "2026-07-20T00:00:00Z")
        self.assertEqual(merged[0]["first_seen"], "2026-07-05T06:05:21Z")

    def test_no_geocode_does_not_blank_existing_address(self):
        """--no-geocode 時に address が空で返っても既存値を消さない。"""
        existing = {"zls-1": {"id": "zls-1", "prefecture": "佐賀県", "city": "佐賀市",
                              "address": "佐賀県佐賀市唐人二丁目",
                              "first_seen": "2026-07-05T06:05:21Z",
                              "last_updated": "2026-07-05T06:05:21Z"}}
        fresh = [{"id": "zls-1", "prefecture": "佐賀県", "city": "", "address": "",
                  "first_seen": "2026-07-20T00:00:00Z",
                  "last_updated": "2026-07-20T00:00:00Z"}]

        merged = collector.merge_with_existing(fresh, existing)

        self.assertEqual(merged[0]["address"], "佐賀県佐賀市唐人二丁目")
        self.assertEqual(merged[0]["city"], "佐賀市")
        self.assertEqual(merged[0]["last_updated"], "2026-07-05T06:05:21Z")

    def test_no_geocode_does_not_overwrite_with_worse_values(self):
        """逆ジオ無しの住所/市区町村は捏造・誤りを含むので既存値を優先する。"""
        existing = {"chibimaruko-1": {"id": "chibimaruko-1", "city": "静岡市葵区",
                                      "address": "静岡県静岡市　葵区追手町",
                                      "first_seen": "2026-07-05T06:06:18Z",
                                      "last_updated": "2026-07-05T06:06:18Z"}}
        fresh = [{"id": "chibimaruko-1", "city": "静岡市葵区",
                  "address": "静岡県静岡市葵区静岡市歴史博物館",
                  "first_seen": "2026-07-20T00:00:00Z",
                  "last_updated": "2026-07-20T00:00:00Z"}]

        merged = collector.merge_with_existing(fresh, existing, no_geocode=True)

        self.assertEqual(merged[0], existing["chibimaruko-1"])

    def test_geocoded_run_may_update_address(self):
        """逆ジオを実行した回は住所の更新を通す (no_geocode との非対称性)。"""
        existing = {"zls-1": {"id": "zls-1", "address": "佐賀県佐賀市唐人二丁目",
                              "first_seen": "2026-07-05T06:05:21Z",
                              "last_updated": "2026-07-05T06:05:21Z"}}
        fresh = [{"id": "zls-1", "address": "佐賀県佐賀市唐人一丁目",
                  "first_seen": "2026-07-20T00:00:00Z",
                  "last_updated": "2026-07-20T00:00:00Z"}]

        merged = collector.merge_with_existing(fresh, existing, no_geocode=False)

        self.assertEqual(merged[0]["address"], "佐賀県佐賀市唐人一丁目")
        self.assertEqual(merged[0]["last_updated"], "2026-07-20T00:00:00Z")

    def test_new_record_is_passed_through(self):
        merged = collector.merge_with_existing(
            [{"id": "imas-20th-machida-loco", "address": "東京都町田市原町田6丁目",
              "first_seen": "2026-07-20T00:00:00Z",
              "last_updated": "2026-07-20T00:00:00Z"}],
            {},
        )

        self.assertEqual(merged[0]["first_seen"], "2026-07-20T00:00:00Z")

    def test_static_fallback_address_is_not_fabricated(self):
        """逆ジオ無しの代替住所にランドマーク名を混ぜない。"""
        records = collector.collect_static(
            {
                "work": "テスト作品",
                "slug": "test",
                "prefecture": "静岡県",
                "source_url": "https://example.com/",
                "places": [{"character": "まる子", "landmark": "静岡市歴史博物館",
                            "city": "静岡市葵区", "lat": 34.97664, "lng": 138.38500}],
            },
            muni={},
            no_geocode=True,
        )

        self.assertEqual(records[0]["address"], "静岡県静岡市葵区")
        self.assertEqual(records[0]["landmark"], "静岡市歴史博物館")

    def test_static_place_may_override_source_url(self):
        """設置場所ごとの出典があればそれを使い、無ければ作品の出典を使う。"""
        records = collector.collect_static(
            {
                "work": "テスト作品",
                "slug": "test",
                "prefecture": "静岡県",
                "source_url": "https://example.com/work",
                "places": [
                    {"character": "まる子", "landmark": "A", "city": "静岡市清水区",
                     "lat": 35.0, "lng": 138.4},
                    {"character": "まる子", "landmark": "B", "city": "静岡市清水区",
                     "lat": 35.1, "lng": 138.5, "source_url": "https://example.com/place"},
                ],
            },
            muni={},
            no_geocode=True,
        )

        self.assertEqual(records[0]["source_url"], "https://example.com/work")
        self.assertEqual(records[1]["source_url"], "https://example.com/place")
        self.assertEqual(records[1]["id"], "test-2")

    def test_public_map_reads_marker_style_from_records(self):
        source = (ROOT / "apps/web/gmanhole_map.html").read_text(encoding="utf-8")

        self.assertIn("markerColor(record)", source)
        self.assertIn("markerLabel(record)", source)
        self.assertNotIn("const WORK_COLORS", source)

    def test_public_map_marks_address_block_points_as_approximate(self):
        """住所の街区から座標化した点を、正確な道案内として見せない。"""
        records = [
            json.loads(line)
            for line in (ROOT / "docs/character_manholes.ndjson").read_text(encoding="utf-8").splitlines()
            if line
        ]
        methods = ("gsi_address_block", "official_site_map_image")
        approximate = [r for r in records if r.get("coordinate_method") in methods]
        self.assertTrue(approximate)
        self.assertTrue(all(r.get("landmark") for r in approximate))
        self.assertFalse(any("。。" in r.get("note", "") for r in records))

        source = (ROOT / "apps/web/gmanhole_map.html").read_text(encoding="utf-8")
        for method in methods:
            self.assertIn(f"{method}:", source)
        self.assertIn("付近まで経路案内", source)
        self.assertIn("travel-popup-approx", source)

    def test_guide_cards_mark_estimated_points_as_approximate(self):
        """作品ガイドの設置場所カードでも、推定の座標を正確な道案内として見せない。"""
        from apps.scraper.generate_character_work_pages import spot_html

        base = {"id": "x", "work": "初音ミク", "character": "雪ミク", "landmark": "大倉山ジャンプ競技場",
                "address": "北海道札幌市中央区宮の森", "lat": 43.05, "lng": 141.29}
        html = spot_html({**base, "coordinate_method": "official_site_map_image"}, None, False)
        self.assertIn("付近まで経路案内", html)
        self.assertIn("設置場所図から推定", html)
        html = spot_html({**base, "coordinate_method": "gsi_address_block"}, None, False)
        self.assertIn("設置住所からのおおよその位置", html)
        exact = spot_html({**base, "coordinate_method": "pokefuta_post_photo_gps"}, None, False)
        self.assertNotIn("付近まで経路案内", exact)
        self.assertNotIn("おおよその位置", exact)


if __name__ == "__main__":
    unittest.main()
