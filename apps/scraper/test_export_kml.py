#!/usr/bin/env python3

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
import unittest.mock
import xml.etree.ElementTree as ET
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("export_kml.py")
sys.path.insert(0, str(MODULE_PATH.parent))
SPEC = importlib.util.spec_from_file_location("export_kml", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(MODULE)

NS = {"kml": MODULE.KML_NS}
import coord_overrides as MODULE_COORD  # noqa: E402


def record(**overrides):
    base = {
        "id": "1",
        "title": "鹿児島県/指宿市",
        "prefecture": "鹿児島県",
        "city": "指宿",
        "address": "鹿児島県指宿市湊1丁目1-1",
        "pokemons": ["イーブイ"],
        "lat": 31.237194,
        "lng": 130.642861,
        "status": "active",
    }
    base.update(overrides)
    return base


def placemarks(tree: ET.ElementTree):
    return tree.getroot().findall(".//kml:Placemark", NS)


def text_of(placemark, tag: str) -> str:
    node = placemark.find(f"kml:{tag}", NS)
    return node.text if node is not None and node.text else ""


class LoadRecordsTest(unittest.TestCase):
    def _write(self, body: str) -> Path:
        tmp = Path(tempfile.mkdtemp()) / "in.ndjson"
        tmp.write_text(body, encoding="utf-8")
        return tmp

    def test_skips_blank_and_malformed_lines(self) -> None:
        path = self._write('{"id":"1"}\n\n  \nnot json\n{"id":"2"}\n')
        self.assertEqual([{"id": "1"}, {"id": "2"}], MODULE._load_records(path))

    def test_skips_non_dict_json(self) -> None:
        path = self._write('{"id":"1"}\n[1,2,3]\n"str"\n')
        self.assertEqual([{"id": "1"}], MODULE._load_records(path))

    def test_missing_file_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            MODULE._load_records(Path(tempfile.mkdtemp()) / "nope.ndjson")


class SafeFloatTest(unittest.TestCase):
    def test_accepts_number_and_numeric_string(self) -> None:
        self.assertEqual(1.5, MODULE._safe_float(1.5))
        self.assertEqual(1.5, MODULE._safe_float("1.5"))

    def test_rejects_none_and_garbage(self) -> None:
        self.assertIsNone(MODULE._safe_float(None))
        self.assertIsNone(MODULE._safe_float(""))
        self.assertIsNone(MODULE._safe_float("北緯31度"))


class FormatNameTest(unittest.TestCase):
    def test_appends_pokemon_names(self) -> None:
        self.assertEqual(
            "鹿児島県/指宿市 (イーブイ)",
            MODULE._format_name(record()),
        )

    def test_joins_multiple_pokemons(self) -> None:
        self.assertEqual(
            "東京都/町田市 (キャタピー, ナゾノクサ, ビードル)",
            MODULE._format_name(record(title="東京都/町田市",
                                       pokemons=["キャタピー", "ナゾノクサ", "ビードル"])),
        )

    def test_falls_back_to_id_when_title_missing(self) -> None:
        self.assertEqual("Poké Lid #7 (イーブイ)", MODULE._format_name(record(id="7", title="")))

    def test_title_only_when_no_pokemons(self) -> None:
        self.assertEqual("鹿児島県/指宿市", MODULE._format_name(record(pokemons=[])))


class RichDescriptionTest(unittest.TestCase):
    """吹き出しは図鑑の詳細ページ（ヒーロー写真・称号・登場ポケモン・設置場所・リンク）に揃える。"""

    META = {"シャワーズ": {"names": {"ja": "シャワーズ", "en": "Vaporeon"},
                         "types": [{"ja": "みず"}], "generation": 1}}

    def _desc(self, rec, **kwargs):
        return MODULE._format_rich_description(rec, **kwargs)

    def test_photo_credit_and_comment(self) -> None:
        photo = {"display_name": "ちょび", "shot_at": "2026-10-30T03:00:00Z", "comment": "  砂むし  の前 "}
        desc = self._desc(record(), photo_url="https://data.pokefuta.com/manhole/image/1_latest.jpeg", photo=photo)
        self.assertIn("<img src='https://data.pokefuta.com/manhole/image/1_latest.jpeg'", desc)
        self.assertIn("📷 ちょび さん・2026年10月30日", desc)
        self.assertIn("「砂むし の前」", desc)

    def test_no_photo_no_img(self) -> None:
        self.assertNotIn("<img", self._desc(record()))

    def test_long_comment_is_truncated(self) -> None:
        desc = self._desc(record(), photo_url="https://x/1.jpeg", photo={"comment": "あ" * 150})
        self.assertIn("あ" * 97 + "…」", desc)

    def test_titles_pokemon_meta_and_location(self) -> None:
        rec = record(pokemons=["シャワーズ"], place_detail="吟松付近の歩道",
                     titles=[{"emoji": "⭐", "label": "シャワーズは全国でここだけ"}])
        desc = self._desc(rec, pokemon_meta=self.META)
        self.assertIn("⭐ シャワーズは全国でここだけ", desc)
        self.assertIn("【登場ポケモン】<br>シャワーズ（Vaporeon・みず・第1世代）", desc)
        self.assertIn("【設置場所】<br>", desc)
        self.assertIn("【設置場所】<br>吟松付近の歩道<br>鹿児島県指宿市湊1丁目1-1", desc)

    def test_coord_fixed_note(self) -> None:
        # 位置を直した蓋だけ、【設置場所】の中に注意を出す（詳細ページの「地図の位置」と同じ）
        note = "📍 公式の位置が実際の場所とずれていたため"
        fixed = self._desc(record(), coord_fixed=True)
        self.assertIn(note, fixed)
        self.assertLess(fixed.index("【設置場所】"), fixed.index(note))
        self.assertLess(fixed.index(note), fixed.index("▶ 経路案内"))
        self.assertNotIn(note, self._desc(record(), coord_fixed=False))

    def test_review_tips_block(self) -> None:
        # 詳細ページと同じチップを、件数と年月つきで【設置場所】の下・経路案内の上に出す
        tips = [{"key": "parking_yes", "label": "🅿️ 駐車場あり", "count": 3, "latest": "2026-11"}]
        desc = self._desc(record(), tips=tips)
        self.assertIn("🅿️ 駐車場あり（口コミ3件・2026/11）", desc)
        order = ["【設置場所】", "【口コミから】", "▶ 経路案内"]
        self.assertEqual(order, sorted(order, key=desc.index))
        self.assertNotIn("【口コミから】", self._desc(record()))
        self.assertNotIn("【口コミから】", self._desc(record(installed=False), tips=tips))

    def test_build_kml_tips_from_reviews_without_comment_text(self) -> None:
        # 原文や名前は出さず、チップだけ。reviews を渡さない（コミットされる KML）ときは出ない
        rec = record(id="1")
        reviews = {"1": [{"comment": "駐車場あります", "display_name": "誰か", "created_at": "2026-11-01T00:00:00Z"}]}
        with_tips = ET.tostring(MODULE.build_kml([rec], include_deleted=False, document_name="t",
                                                 image_dir=Path("/nonexistent"), reviews=reviews).getroot(), encoding="unicode")
        self.assertIn("🅿️ 駐車場あり（口コミ1件", with_tips)
        self.assertNotIn("駐車場あります", with_tips)
        self.assertNotIn("誰か", with_tips)
        without = ET.tostring(MODULE.build_kml([rec], include_deleted=False, document_name="t",
                                               image_dir=Path("/nonexistent")).getroot(), encoding="unicode")
        self.assertNotIn("【口コミから】", without)

    def test_coord_fixed_note_follows_overrides_file(self) -> None:
        # 既定は coord_overrides.is_applied：上書きの座標と同じときだけ（公式の座標のままなら出さない）
        overrides = {"64": {"lat": 44.176286, "lng": 142.392808}}
        with unittest.mock.patch.object(MODULE, "coord_fixed_by_photos",
                                        lambda r: MODULE_COORD.is_applied(r, overrides)):
            self.assertIn("📍", self._desc(record(id="64", lat=44.176286, lng=142.392808)))
            self.assertNotIn("📍", self._desc(record(id="64", lat=44.175974, lng=142.392417)))

    def test_blocks_are_ordered_by_importance(self) -> None:
        # 現地で使う順：設置場所 → 経路案内 → 詳細 → 登場ポケモン → 称号（いちばん下）
        desc = self._desc(record(pokemons=["シャワーズ"], titles=[{"emoji": "⭐", "label": "称号"}]),
                          pokemon_meta=self.META)
        order = ["【設置場所】", "▶ 経路案内", "▶ 詳しく見る", "【登場ポケモン】", "⭐ 称号"]
        self.assertEqual(order, sorted(order, key=desc.index))
        self.assertTrue(desc.endswith("⭐ 称号"))

    def test_text_only_for_my_maps(self) -> None:
        # マイマップは <br> 以外の HTML を外すので、<img> 以外のタグは <br> だけにする
        import re
        desc = self._desc(record(titles=[{"emoji": "⭐", "label": "x"}], place_detail="歩道",
                                 detail_url="https://local.pokemon.jp/manhole/desc/1/"),
                          photo_url="https://x/1.jpeg", photo={"display_name": "a"}, pokemon_meta=self.META)
        self.assertEqual({"img", "br"}, set(re.findall(r"<([a-z]+)", desc)))
        self.assertIn("<br><br>", desc)

    def test_falls_back_to_address_norm(self) -> None:
        desc = self._desc(record(address="", address_norm="新潟県小千谷市城内1-8-22"))
        self.assertIn("新潟県小千谷市城内1-8-22", desc)

    def test_links(self) -> None:
        desc = self._desc(record(detail_url="https://local.pokemon.jp/manhole/desc/1/?is_modal=1"))
        self.assertIn("▶ 詳しく見る（ポケふた図鑑）<br>https://data.pokefuta.com/manholes/1/?utm_source=mymaps&amp;utm_medium=map<br>", desc)
        self.assertIn("▶ 経路案内（Google マップ）<br>https://www.google.com/maps/search/?api=1&amp;query=31.237194,130.642861", desc)
        self.assertIn("<br>https://pokefuta.com/manhole/1?utm_source=mymaps&amp;utm_medium=map<br>", desc)
        # 公式サイトと Google マップには付けない
        self.assertEqual(desc.count("utm_source="), 2)
        self.assertIn("▶ 公式サイト<br>https://local.pokemon.jp/manhole/desc/1/", desc)

    def test_provisional_has_no_photo_studio_link(self) -> None:
        self.assertNotIn("pokefuta.com/manhole/", self._desc(record(provisional=True)))

    def test_preinstall_note(self) -> None:
        desc = self._desc(record(installed=False, installation_note="2027年春に設置"))
        self.assertIn("設置前のポケふたです（2027年春に設置）", desc)
        self.assertNotIn("お知らせ", desc)

    def test_escapes_scraped_text(self) -> None:
        desc = self._desc(record(address="<script>x</script>"))
        self.assertNotIn("<script>", desc)
        self.assertIn("&lt;script&gt;", desc)


class LoadPokemonMetadataTest(unittest.TestCase):
    def test_base_form_and_regional_prefix_both_resolve(self) -> None:
        path = Path(tempfile.mkdtemp()) / "meta.json"
        path.write_text(json.dumps([
            {"names": {"ja": "ロコン", "en": "Vulpix"}, "form": None},
            {"names": {"ja": "ロコン", "en": "Vulpix"}, "form": "alola", "types": [{"ja": "こおり"}]},
        ], ensure_ascii=False), encoding="utf-8")
        meta = MODULE.load_pokemon_metadata(path)
        self.assertIsNone(meta["ロコン"]["form"])
        self.assertEqual("アローラロコン（Vulpix・こおり）", MODULE._pokemon_line("アローラロコン", meta))

    def test_missing_or_broken_file_is_empty(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        (tmp / "broken.json").write_text("{", encoding="utf-8")
        self.assertEqual({}, MODULE.load_pokemon_metadata(tmp / "nope.json"))
        self.assertEqual({}, MODULE.load_pokemon_metadata(tmp / "broken.json"))


class PhotoCreditArgTest(unittest.TestCase):
    def test_photo_credit_is_off_by_default(self) -> None:
        # update-pokefuta.yml はこの既定のまま docs/pokefuta.kml をコミットする。撮影者名を入れない
        with unittest.mock.patch.object(sys, "argv", ["export_kml.py"]):
            self.assertFalse(MODULE._parse_args().photo_credit)

    def test_default_input_has_coordinate_overrides(self) -> None:
        # apps/scraper/pokefuta.ndjson は公式の生の座標。上書き済みの docs 側から作る
        with unittest.mock.patch.object(sys, "argv", ["export_kml.py"]):
            self.assertEqual("docs/pokefuta.ndjson", MODULE._parse_args().input)

    def test_include_deleted_reads_all_records_by_default(self) -> None:
        # docs 側には削除済みが入っていない
        with unittest.mock.patch.object(sys, "argv", ["export_kml.py", "--include-deleted"]):
            self.assertEqual("apps/scraper/pokefuta.ndjson", MODULE._parse_args().input)

    def test_explicit_input_wins(self) -> None:
        argv = ["export_kml.py", "--include-deleted", "--input", "x.ndjson"]
        with unittest.mock.patch.object(sys, "argv", argv):
            self.assertEqual("x.ndjson", MODULE._parse_args().input)


class BuildKmlTest(unittest.TestCase):
    def _build(self, records, include_deleted=False):
        return MODULE.build_kml(records, include_deleted=include_deleted,
                                document_name="Pokéfuta")

    def test_coordinates_are_lng_lat_alt(self) -> None:
        tree = self._build([record()])
        coords = tree.getroot().find(".//kml:coordinates", NS)
        self.assertEqual("130.642861,31.237194,0", coords.text)

    def test_deleted_records_excluded_by_default(self) -> None:
        recs = [record(id="1"), record(id="2", status="deleted")]
        self.assertEqual(1, len(placemarks(self._build(recs))))

    def test_deleted_records_included_when_requested(self) -> None:
        recs = [record(id="1"), record(id="2", status="deleted")]
        self.assertEqual(2, len(placemarks(self._build(recs, include_deleted=True))))

    def test_records_without_coordinates_are_dropped(self) -> None:
        recs = [record(id="1"), record(id="2", lat=None), record(id="3", lng="")]
        self.assertEqual(1, len(placemarks(self._build(recs))))

    def test_placemarks_sorted_by_numeric_id(self) -> None:
        recs = [record(id="10", title="十"), record(id="2", title="二"), record(id="1", title="一")]
        names = [text_of(p, "name") for p in placemarks(self._build(recs))]
        self.assertEqual(["一 (イーブイ)", "二 (イーブイ)", "十 (イーブイ)"], names)

    def test_document_name_defaults_to_the_official_english_term(self) -> None:
        # KML のラベルは全部英語なので、Document 名も公式表記の Poké Lids に
        # 揃える。ここが割れると Google Earth 側の見出しだけ旧称に戻る。
        with unittest.mock.patch.object(sys, "argv", ["export_kml.py"]):
            args = MODULE._parse_args()
        self.assertEqual("Poké Lids", args.document_name)

    def test_document_name_reflects_status_filter(self) -> None:
        active = self._build([record()]).getroot().find(".//kml:name", NS)
        self.assertEqual("Pokéfuta (active only)", active.text)
        every = self._build([record()], include_deleted=True).getroot().find(".//kml:name", NS)
        self.assertEqual("Pokéfuta (all statuses)", every.text)

    def test_output_is_serialisable_and_reparsable(self) -> None:
        tree = self._build([record(), record(id="2", title="東京都/町田市")])
        out = Path(tempfile.mkdtemp()) / "out.kml"
        tree.write(out, encoding="utf-8", xml_declaration=True)
        self.assertEqual(2, len(placemarks(ET.parse(out))))


class ImageIconTest(unittest.TestCase):
    def test_lid_preferred_latest_fallback_and_missing_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            images = Path(tmp)
            for name in ("1_lid.jpeg", "1_latest.jpeg", "2_latest.jpeg"):
                (images / name).touch()
            tree = MODULE.build_kml(
                [record(id=str(i)) for i in (1, 2, 3)], include_deleted=False,
                document_name="Trip", image_dir=images,
            )
            points = placemarks(tree)
            for point, filename in zip(points, ("1_lid.png", "2_latest.png")):
                self.assertEqual(
                    MODULE.ICON_BASE_URL + filename,
                    point.find("kml:Style/kml:IconStyle/kml:Icon/kml:href", NS).text,
                )
                anchor = point.find("kml:Style/kml:IconStyle/kml:hotSpot", NS)
                self.assertEqual("0.5", anchor.get("y"))
            self.assertIsNone(points[2].find("kml:Style", NS))

    def test_balloon_photo_extended_data_and_element_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            images = Path(tmp)
            for name in ("1_lid.jpeg", "1_latest.jpeg"):
                (images / name).touch()
            tree = MODULE.build_kml(
                [record(id="1"), record(id="2")], include_deleted=False, document_name="Trip",
                image_dir=images, photos={"1": {"display_name": "ちょび"}}, photo_credit=True,
            )
            first, second = placemarks(tree)
            photo = MODULE.SITE_URL + "manhole/image/1_latest.jpeg"
            self.assertIn(f"<img src='{photo}'", text_of(first, "description"))
            self.assertIn("📷 ちょび さん", text_of(first, "description"))
            data = {d.get("name"): d.find("kml:value", NS).text
                    for d in first.findall("kml:ExtendedData/kml:Data", NS)}
            self.assertEqual(photo, data["gx_media_links"])
            self.assertEqual({"番号": "1", "都道府県": "鹿児島県", "ポケモン": "イーブイ", "gx_media_links": photo}, data)
            # KML の Feature は Style → ExtendedData → Point の順でないと Google Earth が読み飛ばす
            self.assertEqual(["name", "description", "Style", "ExtendedData", "Point"],
                             [c.tag.split("}")[1] for c in first])
            self.assertNotIn("<img", text_of(second, "description"))
            self.assertNotIn("gx_media_links", ET.tostring(second, encoding="unicode"))

    def test_private_photo_and_credit_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            images = Path(tmp)
            for mid in ("1", "2"):
                (images / f"{mid}_latest.jpeg").touch()
            photos = {"1": {"display_name": "ちょび"}}
            # 2 は代表写真が非公開になって photos から消えたが、_latest.jpeg が残っている
            first, second = placemarks(MODULE.build_kml(
                [record(id="1"), record(id="2")], include_deleted=False, document_name="Trip",
                image_dir=images, photos=photos,
            ))
            self.assertIn("<img", text_of(first, "description"))
            self.assertNotIn("ちょび", text_of(first, "description"))
            self.assertNotIn("<img", text_of(second, "description"))
            self.assertNotIn("gx_media_links", ET.tostring(second, encoding="unicode"))

    def test_generated_icon_is_transparent_png_and_matches_kml(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            images, output = Path(tmp) / "images", Path(tmp) / "icons"
            images.mkdir()
            Image.new("RGB", (100, 120), "red").save(images / "1_lid.jpeg")
            tree = MODULE.build_kml(
                [record()], include_deleted=False, document_name="Trip",
                image_dir=images, icon_output_dir=output,
            )
            url = tree.getroot().find(".//kml:Icon/kml:href", NS).text
            with Image.open(output / url.rsplit("/", 1)[1]) as icon:
                self.assertEqual("PNG", icon.format)
                self.assertEqual((64, 64), icon.size)
                self.assertEqual(0, icon.getpixel((0, 0))[3])
                self.assertEqual(255, icon.getpixel((32, 32))[3])


if __name__ == "__main__":
    unittest.main()
