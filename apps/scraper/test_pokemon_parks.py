"""ポケモン公園の読み込み・詳細ページの欄・特集の対応のテスト。"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import pokemon_parks  # noqa: E402

MODULE_PATH = Path(__file__).with_name("generate_manhole_pages.py")
SPEC = importlib.util.spec_from_file_location("generate_manhole_pages", MODULE_PATH)
pages = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(pages)

ROOT = Path(__file__).resolve().parents[2]
HEADER = "id\tpref_code\tpref_name\tcity\tname\tpokemon\tpark_series\tstatus\topen_date\tlat\tlng\tofficial_url\tnote\tmanhole_id\n"

PARK = {
    "id": "LP01", "pref_name": "福島県", "city": "浪江町", "name": "ラッキー公園 in なみえまち",
    "pokemon": "ラッキー", "status": "open", "open_date": "2021-12-12",
    "official_url": "https://www.pokemon.jp/info/event/detail/20258.html",
    "note": "道の駅なみえ（代表点）", "manhole_id": "91",
}


def _manhole(**overrides) -> dict:
    base = {
        "id": "91", "prefecture": "福島県", "city": "浪江", "address": "福島県浪江町",
        "building": "道の駅なみえ", "lat": 37.49, "lng": 141.0, "pokemons": ["ラッキー"],
        "titles": [], "tags": [], "detail_url": "",
    }
    base.update(overrides)
    return base


def _generate(**kwargs) -> str:
    return pages.generate_html(
        manhole=_manhole(), photo=None, pokemon_meta={}, nearby=[], same_pref=[], pref_total=0,
        same_pokemon=[], id_to_image_url={}, **kwargs,
    )


class LoadParksTest(unittest.TestCase):
    def test_only_open_parks_with_a_manhole_are_loaded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "parks.tsv"
            path.write_text(
                HEADER
                + "A\t07\t福島県\t浪江町\tA公園\tラッキー\tラッキー公園\topen\t2021-12-12\t\t\thttps://x\t\t91\n"
                + "B\t03\t岩手県\t盛岡市\tB公園\tイシツブテ\tイシツブテ公園\tplanned\t2027-04-01\t\t\thttps://x\t\t467\n"
                + "C\t03\t岩手県\t久慈市\tC公園\tイシツブテ\tイシツブテ公園\topen\t2023-04-28\t\t\thttps://x\t\t\n"
                + "\n",
                encoding="utf-8",
            )
            parks = pokemon_parks.load_parks(path)
        self.assertEqual([p["id"] for p in parks], ["A"])
        self.assertEqual(pokemon_parks.load_parks(Path("/nonexistent")), [])

    def test_labels(self) -> None:
        self.assertEqual(pokemon_parks.open_date_label(PARK), "2021年12月12日")
        self.assertEqual(pokemon_parks.host_place(PARK), "道の駅なみえ")
        self.assertEqual(pokemon_parks.host_place({"note": "海岸公園（藤塚地区）。座標は園内のポケふた（474）"}), "海岸公園")

    def test_every_real_park_points_at_an_existing_manhole_nearby(self) -> None:
        """TSV の manhole_id の書き間違いを拾う。公園の代表点と蓋は1km以内にある。"""
        records = {
            str(r["id"]): r
            for r in (json.loads(line) for line in (ROOT / "docs" / "pokefuta.ndjson").open(encoding="utf-8") if line.strip())
        }
        parks = pokemon_parks.load_parks()
        self.assertGreaterEqual(len(parks), 13)
        for park in parks:
            with self.subTest(park=park["id"]):
                self.assertIn(park["manhole_id"], records)
                r = records[park["manhole_id"]]
                self.assertEqual(r["prefecture"], park["pref_name"])
                km = pages.haversine(float(park["lat"]), float(park["lng"]), float(r["lat"]), float(r["lng"]))
                self.assertLess(km, 1.0)

    def test_verified_viewing_hours_in_real_parks(self) -> None:
        parks = pokemon_parks.parks_by_manhole(pokemon_parks.load_parks())
        for manhole_id, close in (("415", "17:00"), ("414", "19:00"), ("300", "17:00")):
            with self.subTest(manhole_id=manhole_id):
                park = parks[manhole_id]
                self.assertIn(close, park["viewing_hours"])
                self.assertTrue(pokemon_parks.is_official_url(park["viewing_hours_url"]))
                self.assertRegex(park["viewing_hours_verified_at"], r"^\d{4}-\d{2}-\d{2}$")

    def test_feature_lists_every_park_manhole(self) -> None:
        feature = json.loads((ROOT / "dataset" / "features" / "pokemon-parks.json").read_text(encoding="utf-8"))
        self.assertTrue(feature["theme"])
        ids = [m["id"] for m in feature["manholes"]]
        self.assertEqual(sorted(ids), sorted(p["manhole_id"] for p in pokemon_parks.load_parks()))


class ManholePageParkTest(unittest.TestCase):
    def test_badge_and_section_for_a_park_manhole(self) -> None:
        html = _generate(park=PARK, park_count=13)
        self.assertIn("hero-badge-park hero-badge-anchor' href='#pokemon-park'>🛝 ポケモン公園の中</a>", html)
        self.assertIn("<section id='pokemon-park' class='park-note section-card'>", html)
        self.assertIn("このポケふたは「ラッキー公園 in なみえまち」（道の駅なみえ）にあります。", html)
        self.assertIn("2021年12月12日に開園しました。", html)
        self.assertIn('href="https://www.pokemon.jp/info/event/detail/20258.html"', html)
        self.assertIn(">ポケモン公式のお知らせ</a>", html)
        self.assertIn('href="/features/pokemon-parks/"', html)
        self.assertIn("全国のポケモン公園とポケふた（13か所）", html)
        # 公園の欄は設置場所の欄より上
        self.assertLess(html.index("id='pokemon-park'"), html.index("class='location-section"))

    def test_municipality_page_is_labelled_as_such(self) -> None:
        park = {**PARK, "official_url": "https://www.city.morioka.iwate.jp/kurashi/midori/koen/1054566.html"}
        self.assertIn(">自治体のお知らせ</a>", _generate(park=park))

    def test_viewing_hours_badge_and_official_source(self) -> None:
        park = {**PARK, "viewing_hours": "11〜2月 8:30〜17:00", "viewing_hours_note": "閉園時に駐車場も施錠",
                "viewing_hours_url": "https://example.jp/hours", "viewing_hours_verified_at": "2026-12-27"}
        html = _generate(park=park)
        self.assertIn("href='#viewing-hours'>⚠ 見学時間に制限あり</a>", html)
        self.assertIn("id='viewing-hours'", html)
        self.assertIn("公式の案内では、開園時間外は見学できません", html)
        self.assertIn("11〜2月 8:30〜17:00", html)
        self.assertIn("閉園時に駐車場も施錠", html)
        self.assertIn('href="https://example.jp/hours"', html)
        self.assertIn("2026-12-27 確認", html)

    def test_unknown_viewing_hours_no_warning(self) -> None:
        html = _generate(park=PARK)
        self.assertNotIn("見学時間に制限あり", html)
        self.assertNotIn("id='viewing-hours'", html)

    def test_official_visit_note_in_location_section(self) -> None:
        note = pages._official_visit_note
        self.assertEqual(
            note({"installation_note": "※ご来場の際は、鈴鹿市伝統産業会館の営業日・時間をご確認ください。"}, None),
            "ご来場の際は、鈴鹿市伝統産業会館の営業日・時間をご確認ください。",
        )
        self.assertIn("チケット", note({"installation_note": "※チケット（有料）が必要です。"}, None))
        # 移設・工事のお知らせ、設置前の蓋、公園の欄に見学時間が出る蓋は出さない
        self.assertEqual(note({"installation_note": "2024年12月2日より記載住所へ移設しました"}, None), "")
        self.assertEqual(note({"installation_note": "開園時間に注意", "installed": False}, None), "")
        self.assertEqual(note({"installation_note": "開園時間に注意"}, {"viewing_hours": "9:00〜19:00"}), "")
        self.assertEqual(note({}, None), "")

        html = pages.generate_html(
            manhole=_manhole(installation_note="※営業日・時間を<ご確認>ください。"), photo=None, pokemon_meta={},
            nearby=[], same_pref=[], pref_total=0, same_pokemon=[], id_to_image_url={},
        )
        self.assertIn("<dt>見学の注意</dt>", html)
        self.assertIn("公式の案内：営業日・時間を&lt;ご確認&gt;ください。", html)
        self.assertNotIn("見学の注意", _generate())

    def test_no_park_no_section(self) -> None:
        html = _generate()
        self.assertNotIn("id='pokemon-park'", html)
        self.assertNotIn("ポケモン公園の中</a>", html)


if __name__ == "__main__":
    unittest.main()
