from __future__ import annotations

import importlib.util
import json
import struct
import tempfile
import unittest
from unittest import mock
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("export_app_snapshot.py")
SPEC = importlib.util.spec_from_file_location("export_app_snapshot", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def ewkb_point_hex(lng: float, lat: float, little: bool = True, srid: int | None = 4326) -> str:
    """テスト用に PostGIS 互換の (E)WKB POINT hex を組み立てる。"""
    endian = "<" if little else ">"
    geom_type = 1 | (0x20000000 if srid is not None else 0)
    raw = struct.pack(f"{endian}B", 1 if little else 0)
    raw += struct.pack(f"{endian}I", geom_type)
    if srid is not None:
        raw += struct.pack(f"{endian}I", srid)
    raw += struct.pack(f"{endian}dd", lng, lat)
    return raw.hex().upper()


class ParseWkbPointTest(unittest.TestCase):
    def test_little_endian_ewkb_with_srid(self) -> None:
        wkb = ewkb_point_hex(130.643147, 31.251983)
        self.assertEqual((31.251983, 130.643147), MODULE.parse_wkb_point(wkb))

    def test_real_world_sample(self) -> None:
        # 実データ形式: 01 (LE) 01000020 (POINT+SRID) E6100000 (SRID 4326) + lng + lat
        wkb = ewkb_point_hex(129.910858, 33.141048)
        self.assertTrue(wkb.startswith("0101000020E6100000"))
        result = MODULE.parse_wkb_point(wkb)
        assert result is not None
        self.assertAlmostEqual(33.141048, result[0])
        self.assertAlmostEqual(129.910858, result[1])

    def test_big_endian(self) -> None:
        wkb = ewkb_point_hex(139.7671, 35.6812, little=False)
        result = MODULE.parse_wkb_point(wkb)
        assert result is not None
        self.assertAlmostEqual(35.6812, result[0])
        self.assertAlmostEqual(139.7671, result[1])

    def test_plain_wkb_without_srid(self) -> None:
        wkb = ewkb_point_hex(135.0, 34.5, srid=None)
        self.assertEqual((34.5, 135.0), MODULE.parse_wkb_point(wkb))

    def test_rejects_non_point_geometry(self) -> None:
        # geometry type 2 = LINESTRING
        raw = struct.pack("<BI", 1, 2) + struct.pack("<dd", 135.0, 34.5)
        self.assertIsNone(MODULE.parse_wkb_point(raw.hex()))

    def test_rejects_out_of_range_coordinates(self) -> None:
        wkb = ewkb_point_hex(200.0, 95.0)
        self.assertIsNone(MODULE.parse_wkb_point(wkb))

    def test_rejects_invalid_hex_and_empty(self) -> None:
        self.assertIsNone(MODULE.parse_wkb_point(""))
        self.assertIsNone(MODULE.parse_wkb_point("zz"))
        self.assertIsNone(MODULE.parse_wkb_point("0101"))


class WriteManholesJsonTest(unittest.TestCase):
    def test_payload_not_mutated_and_output_valid_json(self) -> None:
        payload = {
            "success": True,
            "total": 2,
            "with_photos": 1,
            "skipped_without_location": 0,
            "generated_at": "2026-07-06T00:00:00+00:00",
            "manholes": [
                {"id": 2, "name": "ポケふた", "photo_count": 1},
                {"id": 1, "name": "テスト", "photo_count": 0},
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "manholes.json"
            MODULE.write_manholes_json(payload, out)
            # 非破壊であること
            self.assertIn("manholes", payload)
            self.assertEqual(2, len(payload["manholes"]))
            # 出力が正しい JSON で、内容が一致すること
            loaded = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(payload, loaded)
            # 1マンホール1行のフォーマットであること
            lines = out.read_text(encoding="utf-8").splitlines()
            self.assertEqual(2, sum(1 for l in lines if l.lstrip().startswith('{"id"')))


class LandscapeCoverageTest(unittest.TestCase):
    def test_snapshot_counts_only_public_lid_photos(self):
        manholes = [{"id": i, "location": ewkb_point_hex(139, 35)} for i in [1, 2, 3]]

        def fetch(table, params):
            if table == "manhole":
                return manholes
            # The database filters a public landscape and a private lid out.
            self.assertEqual(params["is_landscape"], "eq.false")
            self.assertEqual(params["visit.is_public"], "eq.true")
            self.assertEqual(params["order"], "id.asc")
            self.assertIn("visit!inner", params["select"])
            return [{"manhole_id": 1}, {"manhole_id": 1}]

        with mock.patch.object(MODULE, "fetch_all", side_effect=fetch), \
             mock.patch.object(MODULE, "apply_place_labels"):
            result = MODULE.build_manholes()
        self.assertEqual(result["with_photos"], 1)
        self.assertEqual([m["photo_count"] for m in result["manholes"]], [1, 0, 0])

    def test_site_stats_do_not_reuse_legacy_coverage_including_landscapes(self):
        response = mock.Mock()
        response.json.return_value = [{"total_manholes_with_photos": 99, "total_posts": 7}]
        with mock.patch.object(MODULE.requests, "post", return_value=response), \
             mock.patch.object(MODULE, "fetch_all", return_value=[{"manhole_id": 1}]) as rows, \
             mock.patch.object(MODULE, "fetch_auth_user_stats", return_value=(0, 0)), \
             mock.patch.object(MODULE, "fetch_first", return_value=None), \
             mock.patch.object(MODULE, "fetch_count", return_value=0):
            result = MODULE.build_site_stats()
        self.assertEqual(result["manholes_with_photos"], 1)
        self.assertEqual(result["posts"], 7)
        self.assertEqual(rows.call_args.args[1]["is_landscape"], "eq.false")
        self.assertEqual(rows.call_args.args[1]["visit.is_public"], "eq.true")
        self.assertEqual(rows.call_args.args[1]["order"], "id.asc")



class ApplyPlaceLabelsTest(unittest.TestCase):
    """アプリ用スナップショットの name が自治体内で重複しないこと。"""

    @staticmethod
    def entry(**kwargs) -> dict:
        base = {
            "id": 1, "title": "鹿児島県/指宿市", "prefecture": "鹿児島県",
            "municipality": "指宿", "city": "指宿", "address": "", "building": "",
            "pokemons": [], "is_active": True,
        }
        base.update(kwargs)
        return base

    def test_duplicated_title_gets_distinct_names(self) -> None:
        # 実マスタに載っている id を使うと overlay_manual_metadata に上書きされるため、
        # 表示名のテストはマスタに無い id を使う
        entries = [
            self.entry(id=9001, address="鹿児島県指宿市湊1丁目1-1", building="指宿中央交番"),
            self.entry(id=9002, address="鹿児島県指宿市湯の浜5丁目25-18", building="砂むし会館砂楽"),
        ]
        MODULE.apply_place_labels(entries)
        self.assertEqual(entries[0]["name"], "指宿市 指宿中央交番")
        self.assertEqual(entries[1]["name"], "指宿市 砂むし会館砂楽")

    def test_unique_title_without_building_keeps_original(self) -> None:
        # 施設名が無い1枚だけの自治体は title のまま県まで見せる
        entries = [self.entry(id=9003, title="北海道/斜里町", prefecture="北海道",
                              municipality="斜里", city="斜里", address="北海道斜里町ウトロ西")]
        MODULE.apply_place_labels(entries)
        self.assertEqual(entries[0]["name"], "北海道/斜里町")

    def test_unique_title_uses_landmark(self) -> None:
        entries = [self.entry(id=9012, title="北海道/斜里町", prefecture="北海道",
                              municipality="斜里", city="斜里", address="北海道斜里町ウトロ西",
                              building="道の駅うとろ・シリエトク")]
        MODULE.apply_place_labels(entries)
        self.assertEqual(entries[0]["name"], "斜里町 道の駅うとろ・シリエトク")

    def test_same_address_falls_back_to_pokemon(self) -> None:
        entries = [
            self.entry(id=9004, title="東京都/町田市", municipality="町田", city="町田",
                       address="東京都町田市原町田5-16", pokemons=["フシギダネ"]),
            self.entry(id=9005, title="東京都/町田市", municipality="町田", city="町田",
                       address="東京都町田市原町田5-16", pokemons=["ヒトカゲ"]),
        ]
        MODULE.apply_place_labels(entries)
        # 共通の住所は情報を持たないので落ちる
        self.assertEqual(entries[0]["name"], "町田市（フシギダネ）")
        self.assertEqual(entries[1]["name"], "町田市（ヒトカゲ）")

    def test_inactive_entry_is_skipped(self) -> None:
        entries = [
            self.entry(id=9006, is_active=False),
            self.entry(id=9010, address="鹿児島県指宿市湯の浜5丁目25-18", building="砂むし会館砂楽"),
        ]
        MODULE.apply_place_labels(entries)
        self.assertNotIn("place_label", entries[0])
        self.assertEqual(entries[0]["name"], "鹿児島県/指宿市")

    def test_null_or_missing_is_active_is_not_treated_as_active(self) -> None:
        # DB の NULL / 欠損が重複判定に混ざると、本来一意な active に
        # place_label が付いてしまう
        entries = [
            self.entry(id=9007, is_active=None, address="鹿児島県指宿市湊1丁目1-1"),
            self.entry(id=9008, address="鹿児島県指宿市東方9300-1"),
            self.entry(id=9009, address="鹿児島県指宿市湯の浜5丁目25-18"),
        ]
        del entries[1]["is_active"]
        MODULE.apply_place_labels(entries)
        for e in entries[:2]:
            self.assertNotIn("place_label", e)
            self.assertEqual(e["name"], "鹿児島県/指宿市")
        # active は1件だけで施設名も無いので place_label は付かない
        self.assertNotIn("place_label", entries[2])

    def test_manual_master_overrides_supabase_typo(self) -> None:
        # Supabase には手動マスタの訂正が届かないので、name を組み立てる前に重ねる
        import json as _json
        import tempfile as _tempfile
        from pathlib import Path as _Path
        master = {"manholes": {"3": {"building": "ふれあいプラザなのはな館",
                                     "place_detail": "敷地内"}}}
        with _tempfile.TemporaryDirectory() as d:
            mp = _Path(d) / "manhole_titles.json"
            mp.write_text(_json.dumps(master, ensure_ascii=False), encoding="utf-8")
            entries = [self.entry(id=3, building="ふれあいプラザなのはな館敷",
                                  address="鹿児島県指宿市東方9300-1")]
            self.assertEqual(MODULE.overlay_manual_metadata(entries, mp), 1)
        self.assertEqual(entries[0]["building"], "ふれあいプラザなのはな館")

    def test_overlay_survives_missing_master(self) -> None:
        from pathlib import Path as _Path
        entries = [self.entry(id=3, building="そのまま")]
        self.assertEqual(
            MODULE.overlay_manual_metadata(entries, _Path("/nonexistent/x.json")), 0)
        self.assertEqual(entries[0]["building"], "そのまま")

    def test_never_empty_name(self) -> None:
        entries = [self.entry(id=9011, title="")]
        MODULE.apply_place_labels(entries)
        self.assertEqual(entries[0]["name"], "ポケふた")


class AttachPhotoSummaryTest(unittest.TestCase):
    def write(self, payload) -> Path:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(payload, tmp, ensure_ascii=False)
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink)
        return Path(tmp.name)

    def test_copies_cover_and_public_count_without_poster(self) -> None:
        path = self.write({"photos": {"1": {
            "manhole_id": 1, "photo_id": "p-1",
            "lid": [0.0003, 0.0203, 0.9886, 0.993], "crop": [0, 0, 1, 1],
            "display_name": "だれか", "public_user_id": "u-1", "url": "https://x/y.jpg",
            "public_photo_count": 7, "gallery": [{"photo_id": "p-2"}],
        }}})
        entries = [{"id": 1}, {"id": 2}]
        self.assertEqual(MODULE.attach_photo_summary(entries, path), 1)
        self.assertEqual(entries[0]["cover"], {
            "photo_id": "p-1",
            "lid": [0.0003, 0.0203, 0.9886, 0.993],
            "crop": [0.0, 0.0, 1.0, 1.0],
        })
        self.assertEqual(entries[0]["public_photo_count"], 7)
        # 写真の無い蓋には何も足さない。誰の写真かは写さない
        self.assertNotIn("cover", entries[1])
        self.assertNotIn("public_photo_count", entries[1])
        dumped = json.dumps(entries, ensure_ascii=False)
        for leaked in ("だれか", "u-1", "https://x/y.jpg", "p-2"):
            self.assertNotIn(leaked, dumped)

    def test_bad_boxes_become_null_and_missing_photo_id_is_skipped(self) -> None:
        path = self.write({"photos": {
            "1": {"photo_id": "p-1", "lid": [0, 0, 1.5, 1], "crop": "x", "public_photo_count": True},
            "2": {"photo_id": "", "lid": [0, 0, 1, 1]},
        }})
        entries = [{"id": 1}, {"id": 2}]
        self.assertEqual(MODULE.attach_photo_summary(entries, path), 1)
        self.assertEqual(entries[0]["cover"], {"photo_id": "p-1", "lid": None, "crop": None})
        self.assertNotIn("public_photo_count", entries[0])
        self.assertNotIn("cover", entries[1])

    def test_missing_or_broken_file_adds_nothing(self) -> None:
        entries = [{"id": 1}]
        self.assertEqual(MODULE.attach_photo_summary(entries, Path("/nonexistent/x.json")), 0)
        broken = self.write({"photos": []})
        self.assertEqual(MODULE.attach_photo_summary(entries, broken), 0)
        self.assertEqual(entries, [{"id": 1}])


class ReviewTipsTest(unittest.TestCase):
    """口コミの旅情報チップ（manhole_reviews.py）を manholes.json に写す。集計値だけで、誰が何を書いたかは写さない。"""

    def write(self, reviews: dict) -> Path:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump({"reviews": reviews}, tmp, ensure_ascii=False)
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink)
        return Path(tmp.name)

    def test_copies_tips_without_text_or_poster(self) -> None:
        path = self.write({"1": [
            {"comment": "駐車場あり。秘密の目印", "display_name": "だれか", "public_user_id": "u-1",
             "shot_at": "2026-10-31T15:00:00+00:00"},
        ]})
        entries = [{"id": 1}, {"id": 2}]
        self.assertEqual(MODULE.attach_review_tips(entries, path), 2)
        self.assertEqual(entries[0]["review_tips"], {
            "tips": [{"key": "parking_yes", "label": "🅿️ 駐車場あり", "count": 1, "latest": "2026-11"}],
            "review_count": 1,
            "missing": None,
        })
        # 口コミの無い蓋にも、呼びかけ用に件数0と駐車場の募集を付ける
        self.assertEqual(entries[1]["review_tips"], {"tips": [], "review_count": 0, "missing": "parking"})
        dumped = json.dumps(entries, ensure_ascii=False)
        for leaked in ("だれか", "u-1", "秘密の目印"):
            self.assertNotIn(leaked, dumped)

    def test_valid_file_without_usable_reviews_still_asks(self) -> None:
        # Codex レビュー（PR #929）: 読めて0件の回は「読めなかった」と分け、呼びかけを付ける
        path = self.write({"1": [{"comment": "48"}]})
        entries = [{"id": 1}]
        self.assertEqual(MODULE.attach_review_tips(entries, path), 1)
        self.assertEqual(entries[0]["review_tips"], {"tips": [], "review_count": 0, "missing": "parking"})

    def test_missing_file_adds_nothing(self) -> None:
        entries = [{"id": 1}]
        self.assertEqual(MODULE.attach_review_tips(entries, Path("/nonexistent/r.json")), 0)
        self.assertEqual(entries, [{"id": 1}])


class RegularTiersTest(unittest.TestCase):
    """称号は公開で訪問したポケふたの枚数（重複なし）で5段階。線は /badges に公開している。"""

    IDS = {"auth-a": "pub-a", "auth-b": "pub-b", "auth-c": "pub-c"}

    @staticmethod
    def visits(user: str, manhole_ids) -> list[dict]:
        return [{"user_id": user, "manhole_id": m} for m in manhole_ids]

    def test_thresholds_match_the_badges_page(self) -> None:
        self.assertEqual(
            (("legend", 150), ("crown", 100), ("ranger", 50), ("regular", 10), ("rookie", 1)),
            MODULE.TIER_MIN_MANHOLES,
        )
        self.assertEqual(150, MODULE.LEGEND_MIN_MANHOLES)

    def test_tier_for_count(self) -> None:
        for count, tier in ((0, None), (1, "rookie"), (9, "rookie"), (10, "regular"), (49, "regular"),
                            (50, "ranger"), (99, "ranger"), (100, "crown"), (149, "crown"), (150, "legend"), (300, "legend")):
            self.assertEqual(tier, MODULE.tier_for_count(count), count)

    def test_counts_distinct_manholes(self) -> None:
        visits = (
            self.visits("auth-a", range(50))
            # 同じ蓋を何度訪問しても1枚
            + self.visits("auth-b", list(range(9)) + [0, 0, 0])
            + self.visits("auth-c", [1])
        )
        self.assertEqual(
            {"pub-a": "ranger", "pub-b": "rookie", "pub-c": "rookie"},
            MODULE.compute_tiers(visits, self.IDS),
        )

    def test_unknown_user_operator_and_missing_manhole_are_skipped(self) -> None:
        operator = next(iter(MODULE.REGULAR_EXCLUDED_PUBLIC_IDS))
        ids = {**self.IDS, "auth-op": operator}
        visits = (
            self.visits("auth-op", range(100))
            + self.visits("auth-x", range(100))
            + self.visits("auth-a", [None] * 100)
        )
        self.assertEqual({}, MODULE.compute_tiers(visits, ids))

    def test_legends_have_public_id_and_name_only_in_name_order(self) -> None:
        tiers = {"pub-a": "legend", "pub-b": "crown", "pub-c": "legend", "pub-d": "legend"}
        users = [
            {"id": "pub-a", "auth_uid": "auth-a", "display_name": "みかん"},
            {"id": "pub-b", "auth_uid": "auth-b", "display_name": "いちご"},
            {"id": "pub-c", "auth_uid": "auth-c", "display_name": " あんず "},
            {"id": "pub-d", "auth_uid": "auth-d", "display_name": None},
        ]
        self.assertEqual(
            [{"id": "pub-c", "name": "あんず"}, {"id": "pub-a", "name": "みかん"}, {"id": "pub-d", "name": "トレーナー"}],
            MODULE.legend_entries(tiers, users),
        )

    def test_legend_photo_is_best_scored_then_newest(self) -> None:
        photos = [
            {"id": "ph-1", "created_at": "2026-10-01", "quality_score": 0.5, "visit": {"user_id": "auth-a"}},
            {"id": "ph-2", "created_at": "2026-09-01", "quality_score": 0.9, "visit": {"user_id": "auth-a"}},
            {"id": "ph-3", "created_at": "2026-10-02", "quality_score": 0.9, "visit": {"user_id": "auth-a"}},
            {"id": "ph-4", "created_at": "2026-10-03", "quality_score": None, "visit": {"user_id": "auth-b"}},
            {"id": "ph-5", "created_at": "2026-10-03", "quality_score": 1.0, "visit": {"user_id": "auth-x"}},
        ]
        self.assertEqual({"pub-a": "ph-3", "pub-b": "ph-4"}, MODULE.pick_legend_photos(photos, self.IDS))

    def test_legend_entry_has_photo_only_when_found(self) -> None:
        tiers = {"pub-a": "legend", "pub-b": "legend"}
        users = [{"id": "pub-a", "display_name": "a"}, {"id": "pub-b", "display_name": "b"}]
        self.assertEqual(
            [{"id": "pub-a", "name": "a", "photo_id": "ph-1"}, {"id": "pub-b", "name": "b"}],
            MODULE.legend_entries(tiers, users, {"pub-a": "ph-1"}),
        )

    def test_output_has_only_public_ids(self) -> None:
        tiers = MODULE.compute_tiers(self.visits("auth-a", range(10)), self.IDS)
        self.assertEqual(["pub-a"], list(tiers))


if __name__ == "__main__":
    unittest.main()


class PickPublicAvatarsTest(unittest.TestCase):
    """写真館の get_public_avatar_photo_id() と同じ条件（本人の公開訪問の写真）だけ出す"""

    def test_only_own_public_photos(self) -> None:
        users = [
            {"id": "p-ok", "auth_uid": "a-1", "avatar_photo_id": "ph-1"},
            {"id": "p-private", "auth_uid": "a-2", "avatar_photo_id": "ph-2"},
            {"id": "p-other", "auth_uid": "a-3", "avatar_photo_id": "ph-3"},
            {"id": "p-missing", "auth_uid": "a-4", "avatar_photo_id": "ph-gone"},
        ]
        photos = [
            {"id": "ph-1", "visit": {"user_id": "a-1", "is_public": True}},
            {"id": "ph-2", "visit": {"user_id": "a-2", "is_public": False}},
            # 他人の訪問の写真（visit_id の付け替えなど）
            {"id": "ph-3", "visit": {"user_id": "a-1", "is_public": True}},
        ]
        result = MODULE.pick_public_avatars(users, photos)
        self.assertEqual(result, {"p-ok": "ph-1"})
        # 公開 JSON に auth UID を出さない
        self.assertNotIn("a-1", json.dumps(result))


class AttachPokemonParksTest(unittest.TestCase):
    """ポケモン公園の中の蓋だけに、写真館が札と欄に使う公園の情報を写す。"""

    def test_only_lids_inside_parks_get_the_park(self) -> None:
        attach_pokemon_parks = MODULE.attach_pokemon_parks
        entries = [{"id": 91}, {"id": 1}]
        parks = [{"id": "LP01", "name": "ラッキー公園 in なみえまち", "pokemon": "ラッキー", "pref_name": "福島県",
                  "city": "浪江町", "note": "道の駅なみえ（代表点）", "open_date": "2021-12-12",
                  "official_url": "https://www.pokemon.jp/info/event/detail/20258.html", "manhole_id": "91",
                  "viewing_hours_url": "http://example.com/"}]
        self.assertEqual(1, attach_pokemon_parks(entries, parks))
        park = entries[0]["pokemon_park"]
        self.assertEqual("ラッキー公園 in なみえまち", park["name"])
        self.assertEqual("道の駅なみえ", park["place"])
        self.assertEqual("福島県", park["prefecture"])
        self.assertEqual("", park["viewing_hours"])
        self.assertEqual("", park["viewing_hours_url"])  # https 以外は出さない
        self.assertEqual("https://data.pokefuta.com/features/pokemon-parks/", park["feature_url"])
        self.assertNotIn("pokemon_park", entries[1])

    def test_real_parks_file_attaches_every_open_park(self) -> None:
        attach_pokemon_parks = MODULE.attach_pokemon_parks
        parks = MODULE.pokemon_parks.load_parks()
        entries = [{"id": int(p["manhole_id"])} for p in parks]
        self.assertEqual(len(parks), attach_pokemon_parks(entries))
