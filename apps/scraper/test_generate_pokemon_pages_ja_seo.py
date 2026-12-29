"""日本語ポケモンページのタイトル・説明文・要約が、実際の設置場所から組み立てられることを固定する。"""

import json
import re
import unittest
from pathlib import Path

from apps.scraper.generate_pokemon_pages import (
    LANG_CONFIGS,
    LP_STRINGS,
    build_co_featured_map,
    generate_html,
    ja_page_heading,
    access_sentence,
    ja_page_title,
    pokemon_features,
    pokemon_trips,
    park_html,
    pokemon_parks_for,
)


def _manhole(mid: str, prefecture: str, city: str, address: str, pokemons: list[str], **extra) -> dict:
    return {"id": mid, "prefecture": prefecture, "city": city, "address": address,
            "title": f"{prefecture}/{city}", "pokemons": pokemons, **extra}


YOKOHAMA = _manhole("314", "神奈川県", "横浜", "神奈川県横浜市西区みなとみらい2丁目1-1",
                    ["コダック", "ピカチュウ", "ワンリキー"],
                    building="日本丸メモリアルパーク", place_label="横浜市 日本丸メモリアルパーク")
SAKURAGICHO = _manhole("300", "神奈川県", "横浜", "神奈川県横浜市中区桜木町1丁目",
                       ["ピカチュウ"], building="桜木町駅前", place_label="横浜市 桜木町駅前")
UJI = _manhole("400", "京都府", "宇治", "京都府宇治市小倉町神楽田56",
               ["ピカチュウ"], building="ニンテンドーミュージアム", place_label="宇治市 ニンテンドーミュージアム")
NISHIGO = _manhole("120", "福島県", "西郷", "福島県西白河郡西郷村大字小田倉", ["ウパー"])

PSYDUCK = {"slug": "psyduck", "names": {"ja": "コダック", "en": "Psyduck"}}
PIKACHU = {"slug": "pikachu", "names": {"ja": "ピカチュウ", "en": "Pikachu"}}


def _html(pokemon: dict, manholes: list[dict], lang: str = "ja", co_featured=None, features=None, trips=None) -> str:
    return generate_html(
        slug=pokemon["slug"],
        pokemon=pokemon,
        manholes=manholes,
        related=[],
        taxonomy_related={},
        image_dir=Path("/nonexistent"),
        lang=lang,
        lang_config=LANG_CONFIGS[lang],
        strings=LP_STRINGS[lang],
        translate_pref=lambda pref: pref,
        co_featured=co_featured,
        features=features,
        trips=trips,
    )


def _title(html: str) -> str:
    return re.search(r"<title>(.*?)</title>", html).group(1)


def _description(html: str) -> str:
    return re.search(r'<meta name="description" content="([^"]*)"', html).group(1)


class JaTitleTests(unittest.TestCase):
    def test_single_lid_names_the_municipality(self):
        self.assertEqual(ja_page_title("コダック", [YOKOHAMA]),
                         "コダックのポケふたは神奈川県横浜市に1枚｜場所・写真・地図")

    def test_one_prefecture_lists_municipalities(self):
        self.assertEqual(ja_page_title("ピカチュウ", [YOKOHAMA, SAKURAGICHO]),
                         "ピカチュウのポケふた2枚｜神奈川県横浜市の場所一覧・地図")

    def test_few_prefectures_are_listed_by_count(self):
        self.assertEqual(ja_page_title("ピカチュウ", [UJI, YOKOHAMA, SAKURAGICHO]),
                         "ピカチュウのポケふた3枚｜神奈川・京都の場所一覧・地図")

    def test_many_prefectures_are_summarized_north_first(self):
        lids = [_manhole(str(i), p, "", "", ["メタモン"]) for i, p in
                enumerate(["三重県", "香川県", "北海道", "宮城県"])]
        self.assertEqual(ja_page_title("メタモン", lids),
                         "メタモンのポケふた4枚｜北海道・宮城など4都道府県の場所一覧・地図")


class JaPageContentTests(unittest.TestCase):
    def test_description_and_summary_use_the_place_and_co_featured_pokemon(self):
        html = _html(PSYDUCK, [YOKOHAMA])
        self.assertEqual(
            _description(html),
            "コダックのポケふた（ポケモンマンホール）は神奈川県横浜市 日本丸メモリアルパークにあります。"
            "ピカチュウ・ワンリキーと一緒に描かれています。設置場所の地図と投稿写真を掲載しています。",
        )
        self.assertIn("コダックのポケふたは全国に1枚、横浜市 日本丸メモリアルパークにあります。"
                      "この蓋にはピカチュウ・ワンリキーも描かれています。", html)

    def test_regional_form_does_not_list_itself(self):
        # すがた違いは蓋の上ではすがた付きの名前（アローラキュウコン）で載っている
        lid = _manhole("67", "北海道", "", "", ["アローラキュウコン", "アローラロコン"],
                       place_label="北海道 テスト公園")
        ninetales = {"slug": "ninetales-alola", "names": {"ja": "キュウコン"}, "form": "alola"}
        html = _html(ninetales, [lid])
        self.assertIn("アローラロコンと一緒に描かれています。", _description(html))
        self.assertIn("この蓋にはアローラロコンも描かれています。", html)
        farfetchd = {"slug": "farfetchd-galar", "names": {"ja": "カモネギ"}, "form": "galar"}
        html = _html(farfetchd, [_manhole("222", "福島県", "", "", ["ガラルカモネギ"])])
        self.assertNotIn("一緒に描かれています", _description(html))

    def test_spelling_variant_does_not_list_itself(self):
        # 蓋のデータは「ゴンべ」（ひらがなのべ）、図鑑の名前は「ゴンベ」
        lid = _manhole("313", "神奈川県", "横浜", "神奈川県横浜市中区", ["ゴンべ", "ビクティニ", "ピカチュウ"],
                       place_label="横浜市 臨港パーク")
        html = _html({"slug": "munchlax", "names": {"ja": "ゴンベ"}}, [lid])
        self.assertIn("ビクティニ・ピカチュウと一緒に描かれています。", _description(html))

    def test_single_lid_description_keeps_the_canonical_place(self):
        # 同じ公園の2枚を区別する「（松原南1）」を落とさない
        lid = _manhole("209", "大阪府", "東大阪", "大阪府東大阪市松原南1丁目", ["ワンパチ", "トゲデマル"],
                       building="花園中央公園", place_label="東大阪市 花園中央公園（松原南1）")
        html = _html({"slug": "yamper", "names": {"ja": "ワンパチ"}}, [lid])
        self.assertIn("は大阪府東大阪市 花園中央公園（松原南1）にあります。", _description(html))

    def test_lid_without_landmark_is_written_without_slash(self):
        html = _html({"slug": "wooper", "names": {"ja": "ウパー"}}, [NISHIGO])
        self.assertNotIn("/", _title(html) + _description(html))
        self.assertIn("福島県西郷村", _description(html))

    def test_item_list_links_every_lid(self):
        html = _html(PIKACHU, [UJI, YOKOHAMA])
        blocks = [json.loads(b) for b in
                  re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
        items = blocks[0]["mainEntity"]["itemListElement"]
        self.assertEqual(blocks[0]["mainEntity"]["numberOfItems"], 2)
        self.assertEqual({i["url"] for i in items}, {"https://data.pokefuta.com/manholes/400/",
                                                     "https://data.pokefuta.com/manholes/314/"})
        self.assertIn({"@type": "ListItem", "position": 1, "name": "宇治市 ニンテンドーミュージアムのポケふた",
                       "url": "https://data.pokefuta.com/manholes/400/"}, items)

    def test_co_featured_replaces_same_generation(self):
        html = generate_html(
            slug="psyduck", pokemon=PSYDUCK, manholes=[YOKOHAMA], related=[],
            taxonomy_related={"same_generation": [("lapras", {"names": {"ja": "ラプラス"}})]},
            image_dir=Path("/nonexistent"), lang="ja", lang_config=LANG_CONFIGS["ja"],
            strings=LP_STRINGS["ja"], translate_pref=lambda p: p,
            co_featured=[("pikachu", PIKACHU)],
        )
        self.assertIn("<h2>コダックと一緒に描かれているポケモン</h2>", html)
        self.assertIn("href='/pokemon/pikachu/'", html)
        self.assertNotIn("同じ世代のポケモン", html)

    def test_other_languages_keep_their_templates(self):
        html = _html(PSYDUCK, [YOKOHAMA], lang="en")
        self.assertEqual(_title(html), "Psyduck Poké Lids | Pokémon Manhole Map of Japan")
        self.assertNotIn("mainEntity", html)


class HeadingTests(unittest.TestCase):
    """h1・og:title を title にそろえる（「◯◯のポケふた一覧」だと Google が検索結果のタイトルをそれに書き換えていた）。"""

    def test_single_lid_heading_says_where_and_drops_list(self):
        heading = ja_page_heading("コダック", [YOKOHAMA])
        self.assertEqual(heading, "コダックのポケふたは神奈川県横浜市に1枚")
        self.assertNotIn("一覧", heading)

    def test_many_lids_heading_keeps_count_and_area(self):
        heading = ja_page_heading("ピカチュウ", [YOKOHAMA, SAKURAGICHO, UJI])
        self.assertEqual(heading, "ピカチュウのポケふた3枚（神奈川・京都）")
        self.assertTrue(ja_page_title("ピカチュウ", [YOKOHAMA, SAKURAGICHO, UJI]).startswith("ピカチュウのポケふた3枚｜"))

    def test_page_uses_heading_for_h1_and_og_title(self):
        html = _html(PSYDUCK, [YOKOHAMA])
        self.assertIn("<h1>コダックのポケふたは神奈川県横浜市に1枚</h1>", html)
        self.assertIn('property="og:title" content="コダックのポケふたは神奈川県横浜市に1枚"', html)
        self.assertNotIn("<h1>コダックのポケふた一覧</h1>", html)


class PokemonFeatureTests(unittest.TestCase):
    def test_features_follow_the_pokemon_field_not_the_slug(self):
        ibusuki = {"slug": "ibusuki-eevee", "title": "指宿のイーブイ9枚", "pokemon": ["eevee", "vaporeon"]}
        miyazaki = {"slug": "miyazaki-exeggcute", "title": "ナッシー", "pokemon": ["exeggutor"]}
        plain = {"slug": "kochi-2026-autumn", "title": "新作"}
        result = pokemon_features([ibusuki, miyazaki, plain])
        self.assertEqual([f["slug"] for f in result["vaporeon"]], ["ibusuki-eevee"])
        self.assertNotIn("exeggcute", result)  # slug から推さない
        self.assertNotIn("autumn", result)

    def test_feature_link_is_shown_only_when_given(self):
        feature = {"slug": "ibusuki-eevee", "title": "日本で最初のポケふた、指宿のイーブイ9枚"}
        html = _html(PSYDUCK, [YOKOHAMA], features=[feature])
        self.assertIn('href="/features/ibusuki-eevee/"', html)
        self.assertIn("<small>特集</small>日本で最初のポケふた、指宿のイーブイ9枚", html)
        self.assertNotIn('class="poke-feature"', _html(PSYDUCK, [YOKOHAMA]))
        self.assertIn('data-track="pokemon_feature_click"', html)
        self.assertIn("PokefutaAnalytics.bindClickTracking(", html)


class AccessAndTripTests(unittest.TestCase):
    """1枚の蓋は公式や AI の概要に場所を答えられてしまうので、駅からの近さと回り方を出す。"""

    def test_access_sentence_counts_station_tags(self):
        front = {**YOKOHAMA, "tags": ["station_front"]}
        near = {**SAKURAGICHO, "tags": ["near_station"]}
        self.assertEqual(access_sentence([front]), "駅前（最寄り駅の中心から150m以内）にあります。")
        self.assertEqual(access_sentence([near]), "最寄り駅から500m以内にあり、駅から歩いて行けます。")
        # 500m以内は駅前も含めた数（near_station は150m超だけの区分）
        self.assertEqual(access_sentence([front, near, UJI]), "3枚のうち2枚は駅から500m以内で、そのうち1枚は駅前（150m以内）です。")
        self.assertEqual(access_sentence([front, UJI]), "2枚のうち1枚は駅前（150m以内）にあります。")
        self.assertEqual(access_sentence([near, UJI]), "2枚のうち1枚は駅から500m以内にあります。")
        self.assertEqual(access_sentence([UJI]), "")

    def test_trips_are_unique_and_largest_first(self):
        small = {"path": "/trip/uji/", "name": "宇治", "count": 3, "time": ""}
        big = {"path": "/trip/yokohama/", "name": "横浜", "count": 5, "time": "約2時間"}
        trips = pokemon_trips([YOKOHAMA, SAKURAGICHO, UJI], {"314": big, "300": big, "400": small})
        self.assertEqual([t["path"] for t in trips], ["/trip/yokohama/", "/trip/uji/"])

    def test_page_shows_access_and_trip_only_in_japanese(self):
        trip = {"path": "/trip/yokohama/", "name": "横浜", "count": 5, "time": "約2時間"}
        lid = {**YOKOHAMA, "tags": ["station_front"]}
        html = _html(PSYDUCK, [lid], trips=[trip])
        self.assertIn('<p class="poke-access">駅前（最寄り駅の中心から150m以内）にあります。</p>', html)
        self.assertIn('href="/trip/yokohama/" data-track="pokemon_trip_click"', html)
        self.assertIn("横浜のポケふた5枚の回り方（約2時間）", html)
        en = _html(PSYDUCK, [lid], lang="en", trips=[trip])
        self.assertNotIn('class="poke-access"', en)
        self.assertNotIn('class="poke-trip"', en)


class CoFeaturedMapTests(unittest.TestCase):
    def test_pokemon_on_the_same_lid_link_each_other(self):
        index = {"psyduck": (PSYDUCK, [YOKOHAMA]), "pikachu": (PIKACHU, [YOKOHAMA, UJI])}
        result = build_co_featured_map(index)
        self.assertEqual([s for s, _ in result["psyduck"]], ["pikachu"])
        self.assertEqual([s for s, _ in result["pikachu"]], ["psyduck"])


if __name__ == "__main__":
    unittest.main()


class PokemonParkSectionTest(unittest.TestCase):
    """推しポケモンの公園は、ポケモンのページ（日本語）から園内のポケふたへ案内する。"""

    PARKS = [
        {"id": "LP02", "pref_name": "福島県", "city": "郡山市", "name": "ラッキー公園 in こおりやまし",
         "pokemon": "ラッキー", "park_series": "ラッキー公園", "open_date": "2022-03-28",
         "note": "開成山公園（代表点）", "manhole_id": "249"},
        {"id": "LP01", "pref_name": "福島県", "city": "浪江町", "name": "ラッキー公園 in なみえまち",
         "pokemon": "ラッキー", "park_series": "ラッキー公園", "open_date": "2021-12-12",
         "note": "道の駅なみえ（代表点）", "manhole_id": "91"},
        {"id": "YD01", "pref_name": "香川県", "city": "綾川町", "name": "ヤドン公園",
         "pokemon": "ヤドン", "park_series": "ヤドン公園", "open_date": "2023-04-14", "manhole_id": "298"},
    ]

    def test_parks_of_the_pokemon_in_opening_order_with_links_to_the_lids(self) -> None:
        parks = pokemon_parks_for("ラッキー", [], self.PARKS)
        self.assertEqual(["LP01", "LP02"], [p["id"] for p in parks])
        html = park_html("ラッキー", parks, 13)
        self.assertIn("ラッキー公園は福島県に2か所", html)
        self.assertIn('href="/manholes/91/"', html)
        self.assertIn("浪江町・道の駅なみえ", html)
        self.assertIn("全国のポケモン公園とポケふた（13か所）", html)

    def test_lid_of_the_pokemon_inside_another_pokemons_park(self) -> None:
        parks = pokemon_parks_for("ピカチュウ", [{"id": "298", "pokemons": ["ヤドン", "ピカチュウ"]}], self.PARKS)
        self.assertEqual(["YD01"], [p["id"] for p in parks])
        self.assertIn("ポケモン公園（ポケモンの遊具がある公園）の中にも", park_html("ピカチュウ", parks, 13))

    def test_regional_form_does_not_take_the_normal_forms_park(self) -> None:
        """アローライシツブテのページに、イシツブテ公園（通常のイシツブテの蓋）を出さない。"""
        parks = [{"id": "IS01", "name": "イシツブテ公園 in くじ", "pokemon": "イシツブテ", "manhole_id": "299"}]
        lids = [{"id": "299", "pokemons": ["イシツブテ"]}]
        self.assertEqual([], pokemon_parks_for("アローライシツブテ", lids, parks))
        self.assertEqual(["IS01"], [p["id"] for p in pokemon_parks_for("イシツブテ", lids, parks)])

    def test_no_park_no_section(self) -> None:
        self.assertEqual("", park_html("ピカチュウ", pokemon_parks_for("ピカチュウ", [{"id": "1"}], self.PARKS), 13))
