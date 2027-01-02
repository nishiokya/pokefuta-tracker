from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from apps.scraper import generate_sitemap as SITEMAP
from apps.scraper import generate_prefecture_pages as PREF
from apps.scraper import generate_trip_pages as MODULE
from apps.scraper import rakuten_affiliate as RAKUTEN
from apps.scraper import visit_durations as VD


def _crumbs(html: str) -> list[tuple[str, str]]:
    """ページの JSON-LD からパンくずの (名前, URL) を取り出す。"""
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        data = json.loads(block)
        nodes = data.get("@graph", [data])
        for node in nodes:
            crumb = node if node.get("@type") == "BreadcrumbList" else node.get("breadcrumb")
            if crumb:
                return [(i["name"], i["item"]) for i in crumb["itemListElement"]]
    return []


def _record(mid: str, city: str, lat: float, lng: float, prefecture: str = "大阪府", **extra) -> dict:
    return {
        "id": mid, "prefecture": prefecture, "city": city, "address": f"{prefecture}{city}市{mid}",
        "lat": lat, "lng": lng, "pokemons": ["コイル"], "status": "active", "installed": True,
        **extra,
    }


RECORDS = [
    _record("206", "東大阪", 34.67979, 135.60122),
    _record("210", "東大阪", 34.66949, 135.63059),
    _record("209", "東大阪", 34.66768, 135.62631),
    _record("207", "東大阪", 34.66771, 135.63989),
    _record("208", "東大阪", 34.68068, 135.65079),
    _record("148", "斑鳩", 34.6110, 135.7350, prefecture="奈良県"),
    _record("149", "斑鳩", 34.6120, 135.7370, prefecture="奈良県"),
    # 登録していない、近くにまとまった市（特集ページの「まとまっている場所」に出る）
    _record("1", "吹田", 34.760, 135.520),
    _record("2", "吹田", 34.762, 135.521),
    # 離れた市（出ない）
    _record("3", "堺", 34.50, 135.40),
    _record("4", "堺", 34.60, 135.50),
]
AREAS = [
    {"slug": "higashiosaka", "prefecture": "大阪府", "name": "東大阪",
     "manhole_ids": ["206", "210", "209", "207", "208"]},
    {"slug": "ikaruga", "prefecture": "奈良県", "name": "斑鳩", "manhole_ids": ["148", "149"]},
]
DURATIONS = {
    "measured_on": "2026-10-11",
    "entries": [{"manhole_ids": ["206", "207", "208", "209", "210"], 
                 "p25_minutes": 84, "p75_minutes": 150,
                 "common_order": ["206", "210", "209", "207", "208"]}],
}


class AreaTest(unittest.TestCase):
    def test_time_section_respects_local_transport_and_partial_duration(self):
        entry = {"measured_label": "川沿いの2か所", "p25_minutes": 10, "p75_minutes": 25}
        area = {"mode_label": "徒歩＋船"}
        html = MODULE._time_html(area, RECORDS, entry, {})
        self.assertIn("川沿いの2か所で約10分〜25分", html)
        self.assertIn("徒歩＋船", html)
        self.assertNotIn("バスや自転車", html)
        self.assertIn("徒歩＋船", MODULE._time_html(area, RECORDS, None, {}))


    def test_scenery_matches_stop_and_uses_first_public_photo(self):
        photos = [{"manhole_id": 206, "id": "new"}, {"manhole_id": 206, "id": "old"}]
        urls = MODULE.landscape_urls({"features": {"landscape": {"photos": photos}}})
        records = [r for r in RECORDS if r["city"] == "東大阪"]
        html = MODULE.scenery_html(records, urls)
        self.assertIn("/photo/new?", html)
        self.assertNotIn("/photo/old?", html)
        self.assertEqual(MODULE.scenery_html([{"id": "999"}], urls), "")
        self.assertEqual(MODULE.scenery_html(records, MODULE.landscape_urls({})), "")
        route = MODULE._route_html({}, records, False, None, urls)
        self.assertEqual(route.count('class="trip-scene"'), 1)
        self.assertIn('href="#manhole-206"', route.split('class="trip-scene"')[1].split("</li>")[0])


    def test_scenery_prefers_by_manhole_and_falls_back_to_features(self):
        urls = MODULE.landscape_urls({
            "by_manhole": {"206": {"landscape": {"total": 2, "photos": [{"id": "place"}, {"id": "other"}]}},
                           "210": {"snow": {"total": 1, "photos": [{"id": "snow"}]}}, "209": None},
            "features": {"landscape": {"photos": [{"manhole_id": 206, "id": "new"}, {"manhole_id": 210, "id": "hero"}]}},
        })
        self.assertEqual(set(urls), {"206", "210"})
        self.assertIn("/photo/place?", urls["206"])
        self.assertIn("/photo/hero?", urls["210"])

    def test_leg_minutes_use_only_the_same_direction(self):
        route = [r for r in RECORDS if r["city"] == "東大阪"][:3]  # 206 → 210 → 209
        durations = {"next": {"206": [{"id": "210", "median_minutes": 74}],
                              "209": [{"id": "210", "median_minutes": 5}]}}
        # 210→209 は集計に無い（209→210 はあるが向きが逆なので使わない）
        self.assertEqual(MODULE.leg_minutes(route, durations), [74, None])
        self.assertEqual(MODULE.leg_minutes(route, {}), [None, None])
        html = MODULE._route_html({}, route, False, None, None, durations)
        self.assertIn("次まで約1時間10分<small>（直線約", html)
        self.assertIn("中央値", html)
        # 一部の地点の時間だけ出すエリア（宇治の館内の1枚など）は、その地点どうしの区間だけ
        partial = {"duration": {"manhole_ids": ["206", "209"], "label": "x"}}
        self.assertEqual(MODULE.leg_minutes(route, durations, partial), [None, None])
        # 時間が1区間も無いときは、時間の注記を出さない
        self.assertNotIn("中央値", MODULE._route_html({}, route, False, None, None, {}))

    def test_howto_answers_order_time_mode_and_slowest_leg(self):
        records = [r for r in RECORDS if r["city"] == "東大阪"]
        entry = DURATIONS["entries"][0]
        route, common = MODULE.area_route(records, entry)
        durations = {"next": {"206": [{"id": "210", "median_minutes": 30}],
                              "210": [{"id": "209", "median_minutes": 8}],
                              "209": [{"id": "207", "median_minutes": 12}],
                              "207": [{"id": "208", "median_minutes": 20}]}}
        sentences = MODULE.howto_sentences(AREAS[0], records, route, common, entry, durations)
        self.assertIn("いちばん多く回られています", sentences[0])
        self.assertIn("全5か所を1日で回った人は、たいてい1時間20分〜2時間半", sentences[1])
        self.assertTrue(any("続けて歩いて回れます" in s for s in sentences))
        self.assertIn("約30分", sentences[-1])
        # 区間の時間が1つでも欠けていると「いちばん時間がかかりやすい」は書かない
        partial_legs = {"next": {"206": [{"id": "210", "median_minutes": 30}]}}
        self.assertFalse(any("いちばん時間がかかりやすい" in s for s in
                             MODULE.howto_sentences(AREAS[0], records, route, common, entry, partial_legs)))
        # 手で書いた移動手段（船など）があれば、距離からの推測は書かない
        boat = MODULE.howto_sentences({**AREAS[0], "mode_label": "徒歩＋船"}, records, route, common, None, {})
        self.assertIn("移動は徒歩＋船が目安です。", boat)
        self.assertFalse(any("直線" in s for s in boat[1:]))

    def test_caution_leads_the_tips_and_the_description(self):
        records = [r for r in RECORDS if r["city"] == "東大阪"]
        area = {**AREAS[0], "caution": "1枚は館内にあり、入館チケットが必要です。"}
        route, common = MODULE.area_route(records, None)
        self.assertEqual(MODULE.howto_sentences(area, records, route, common, None, {})[0], area["caution"])
        with tempfile.TemporaryDirectory() as tmp:
            html = MODULE.build_area_page(area, records, DURATIONS, {}, [(area, records)], {})
        description = re.search(r'name="description" content="(.*?)"', html).group(1)
        self.assertTrue(description.startswith("大阪府・東大阪のポケふた5枚の回り方。1枚は館内にあり"))
        self.assertIn("移動の目安は", description)
        self.assertIn("<title>東大阪のポケふた5枚の回り方｜", html)

    def test_description_claims_popular_order_only_with_recorded_routes(self):
        self.assertEqual(MODULE._description_route_phrase(True, {"common_order": []}, [10]), "よく回られる順番と区間ごとの時間。")
        # 撮影記録の順路が無い（能登・小笠原）なら距離から作った順番として書く
        self.assertEqual(MODULE._description_route_phrase(False, {"p25_minutes": 1}, [10]), "回る順番の目安と区間ごとの時間。")
        self.assertEqual(MODULE._description_route_phrase(True, None, [None]), "回る順番の目安。")
        records = [r for r in RECORDS if r["city"] == "東大阪"]
        html = MODULE.build_area_page(AREAS[0], records, {"entries": []}, {}, [(AREAS[0], records)], {})
        description = re.search(r'name="description" content="(.*?)"', html).group(1)
        self.assertIn("回る順番の目安。", description)
        self.assertNotIn("よく回られる", description)

    def test_index_answers_which_areas_are_easy_in_the_hero_order(self):
        records = [r for r in RECORDS if r["city"] == "東大阪"]
        ikaruga = [r for r in RECORDS if r["city"] == "斑鳩"]
        text = MODULE.hero_answer([(AREAS[1], ikaruga), (AREAS[0], records)])
        self.assertEqual(text, "1日で回りやすいのは、斑鳩（奈良県・2枚）、東大阪（大阪府・5枚）など。")

    def test_hero_scenes_follow_the_route_and_need_two_photos(self):
        records = [r for r in RECORDS if r["city"] == "東大阪"]
        urls = {"206": "https://x/a", "209": "https://x/b", "208": "https://x/c"}
        html = MODULE.hero_scenes_html(records, urls)
        self.assertEqual(html.count("<figure>"), 3)
        self.assertLess(html.index("x/a"), html.index("x/b"))
        self.assertIn("<b>3</b>", html)  # 番号は回る順番のまま（写真の無い地点を詰めない）
        self.assertEqual(MODULE.hero_scenes_html(records, {"206": "https://x/a"}), "")
        self.assertEqual(MODULE.hero_scenes_html(records, None), "")

    def test_area_with_a_missing_or_preinstalled_stop_is_skipped(self) -> None:
        by_id = {r["id"]: r for r in RECORDS}
        self.assertIsNotNone(MODULE.area_records(AREAS[0], by_id))
        self.assertIsNone(MODULE.area_records({**AREAS[0], "manhole_ids": ["206", "999"]}, by_id))
        pre = dict(by_id, **{"210": {**by_id["210"], "installed": False}})
        self.assertIsNone(MODULE.area_records(AREAS[0], pre))

    def test_common_order_wins_over_the_shortest_route(self) -> None:
        records = [r for r in RECORDS if r["city"] == "東大阪"]
        route, common = MODULE.area_route(records, DURATIONS["entries"][0])
        self.assertTrue(common)
        self.assertEqual([r["id"] for r in route], ["206", "210", "209", "207", "208"])
        _, common = MODULE.area_route(records, None)
        self.assertFalse(common)

    def test_compact_places_skip_registered_and_spread_out_ones(self) -> None:
        taken = {frozenset(a["manhole_ids"]) for a in AREAS}
        names = [name for name, *_ in MODULE.compact_places(RECORDS, {}, taken)]
        self.assertIn("大阪府 吹田市", names)
        self.assertNotIn("大阪府 堺市", names)
        self.assertNotIn("大阪府 東大阪市", names)


    def test_compact_place_with_measured_time_does_not_claim_no_data(self) -> None:
        durations = {"entries": [{"manhole_ids": ["1", "2"], "p25_minutes": 20, "p75_minutes": 30}]}
        (name, _, _, _, time), = [
            c for c in MODULE.compact_places(RECORDS, {}, set(), durations) if "吹田" in c[0]
        ]
        self.assertEqual(time, "約20分〜30分")
        index = MODULE.build_index_page([], durations, MODULE.compact_places(RECORDS, {}, set(), durations))
        self.assertNotIn("まだ実績はありません", index)
        self.assertIn("所要時間約20分〜30分", index)
        # 市区町村ページと共用の <head> でサイト名が二重にならない
        self.assertIn("<title>ポケふたの回り方｜1日で回れるエリア別ルートと所要時間｜ポケふた図鑑</title>", index)

    def test_description_promises_maps_only_when_the_link_exists(self) -> None:
        """離れた区間（15km超）があると順路リンクを出さないので、説明文でも約束しない。"""
        far = [_record("31", "能登", 37.0, 136.9, prefecture="石川県"),
               _record("32", "能登", 37.4, 137.2, prefecture="石川県")]
        area = {"slug": "noto", "prefecture": "石川県", "name": "能登", "manhole_ids": ["31", "32"]}
        page = MODULE.build_area_page(area, far, {}, {}, [(area, far)], {})
        self.assertNotIn("Google マップの経路案内付き", page)
        # 順路リンクの有無は計測名で見る
        self.assertNotIn('data-track="trip_route_open"', page)
        near_page = MODULE.build_area_page(AREAS[0], RECORDS[:5], DURATIONS, {}, [], {})
        self.assertIn("Google マップの経路案内付き", near_page)
        self.assertIn('data-track="trip_route_open"', near_page)

    def test_area_page_has_rakuten_hotel_and_car_links_for_its_prefecture(self) -> None:
        page = MODULE.build_area_page(AREAS[0], RECORDS[:5], DURATIONS, {}, [], {})
        aside = page[page.index('<aside class="rakuten-affiliate rakuten-affiliate--sp"'):]
        aside = aside[:aside.index("</aside>")]
        self.assertIn('aria-label="広告"', aside)
        self.assertIn("hb.afl.rakuten.co.jp/hgc/59e54b6b.42820fd9.59e54b6c.866c5f88/", aside)
        # 宿は県ではなくエリアに近い楽天の地区（東大阪 → 枚方・守口・東大阪）
        self.assertIn("pc=https%3A%2F%2Ftravel.rakuten.co.jp%2Fyado%2Fosaka%2Ftoubu.html&", aside)
        self.assertIn("東大阪の宿を探す", aside)
        self.assertIn("大阪府のレンタカーを探す", aside)
        self.assertIn("pc=https%3A%2F%2Fcars.travel.rakuten.co.jp%2Fcars%2Farea%2Fkinki%2Fosaka%2F", aside)
        self.assertIn("&amp;link_type=text", aside)
        self.assertEqual(2, aside.count('rel="nofollow sponsored noopener"'))
        self.assertIn('data-destination="rakuten_hotel"', aside)
        self.assertIn('data-destination="rakuten_rental_car"', aside)
        self.assertIn('data-surface="trip_area"', aside)
        self.assertIn(".rakuten-affiliate-links a", page)
        self.assertNotIn("adsense", page)
        # 成果を見るため目立つ位置に置く: 回る順番（と観光プラン）の後・地図の前
        self.assertLess(page.index('id="route-heading"'), page.index('<aside class="rakuten-affiliate rakuten-affiliate--sp"'))
        self.assertLess(page.index('<aside class="rakuten-affiliate rakuten-affiliate--sp"'), page.index('id="map-heading"'))

    def test_pc_card_sits_under_the_time_and_hides_the_text_block_on_pc(self) -> None:
        page = MODULE.build_area_page(AREAS[0], RECORDS[:5], DURATIONS, {}, [], {})
        card = page[page.index('<aside class="rakuten-card"'):]
        card = card[:card.index("</aside>")]
        self.assertIn('aria-label="広告"', card)
        self.assertIn("広告・楽天トラベル", card)
        self.assertIn("東大阪に泊まってポケふた旅", card)
        self.assertIn("東大阪の宿を探す", card)
        self.assertIn("大阪府のレンタカーを探す", card)
        self.assertEqual(2, card.count('rel="nofollow sponsored noopener"'))
        self.assertEqual(2, card.count('data-surface="trip_area_card"'))
        self.assertIn('data-track="trip_affiliate_click"', card)
        # 「かかる時間」のすぐ下、回る順番より前
        self.assertLess(page.index('id="time-heading"'), page.index('<aside class="rakuten-card"'))
        self.assertLess(page.index('<aside class="rakuten-card"'), page.index('id="route-heading"'))
        # カードは PC だけ、文字の枠はスマホだけ
        self.assertIn(".rakuten-card { display: none; }", page)
        self.assertIn(".rakuten-affiliate--sp { display: none; }", page)

    def test_hero_photos_are_lazy_so_phones_do_not_load_them(self) -> None:
        route = [r for r in RECORDS if MODULE.pref.tile_image_url(str(r["id"]), MODULE.IMAGE_DIR)][:4]
        html = MODULE._hero_photos_html(route)
        self.assertIn('class="hero-side"', html)
        self.assertEqual(html.count("<img "), html.count('<img loading="lazy" '))
        self.assertIn("trip_manhole_click", html)
        self.assertNotIn("prefecture_manhole_click", html)

    def test_experience_matches_route_on_mobile_and_desktop(self) -> None:
        area = next(a for a in MODULE.load_trip_areas() if a["slug"] == "kyoto")
        for html in (MODULE._affiliate_html(area, "kyoto"), MODULE._affiliate_card_html(area, "kyoto", [])):
            self.assertEqual(1, html.count('data-destination="rakuten_experience"'))
            self.assertIn("京都水族館の入館券", html)
            self.assertIn("experiences.travel.rakuten.co.jp%2Fexperiences%2F63488", html)
            self.assertEqual(3, html.count('rel="nofollow sponsored noopener"'))
        other = dict(area, manhole_ids=["159", "160"])
        self.assertNotIn("rakuten_experience", MODULE._affiliate_html(other, "kyoto"))

    def test_island_trip_card_has_no_rental_car(self) -> None:
        html = MODULE._affiliate_card_html(
            {"slug": "ogasawara", "name": "小笠原（父島）", "prefecture": "東京都"}, "tokyo", [])
        self.assertIn("小笠原（父島）の宿を探す", html)
        self.assertNotIn("レンタカー", html)

    def test_hotel_areas_cover_every_registered_trip_in_its_prefecture(self) -> None:
        areas = MODULE.load_trip_areas()
        for area in areas:
            hotel = RAKUTEN.TRIP_HOTEL_AREAS.get(area["slug"])
            self.assertIsNotNone(hotel, area["slug"])
            self.assertEqual(PREF.PREFECTURE_SLUGS[area["prefecture"]], hotel.split("/")[0], area["slug"])

    def test_island_trip_has_no_rental_car_button(self) -> None:
        area = {"slug": "ogasawara", "prefecture": "東京都", "name": "小笠原（父島）"}
        html = MODULE._affiliate_html(area, "tokyo")
        self.assertIn("yado%2Ftokyo%2FOgasawara.html", html)
        self.assertNotIn("rakuten_rental_car", html)

    def test_breadcrumb_json_ld_matches_the_visible_trail(self) -> None:
        page = MODULE.build_area_page(AREAS[0], RECORDS[:5], DURATIONS, {}, [], {})
        self.assertEqual(
            [name for name, _ in _crumbs(page)], ["ポケふた図鑑", "ポケふた旅", AREAS[0]["name"]]
        )
        self.assertEqual(_crumbs(page)[1][1], "https://data.pokefuta.com/trip/")
        index = MODULE.build_index_page([], DURATIONS, [])
        self.assertEqual([name for name, _ in _crumbs(index)], ["ポケふた図鑑", "ポケふた旅"])
        self.assertIn('<a href="/">ポケふた図鑑</a>', index)


    def test_trip_summaries_put_measured_areas_first(self) -> None:
        summaries = MODULE.trip_summaries(RECORDS, list(reversed(AREAS)), DURATIONS)
        self.assertEqual([s[1] for s in summaries], ["/trip/higashiosaka/", "/trip/ikaruga/"])
        self.assertEqual(summaries[0][3], "約1時間20分〜2時間半")
        self.assertEqual(summaries[1][3], "")

    def test_card_thumbs_follow_the_route_and_fold_extras(self) -> None:
        records = [r for r in RECORDS if r["city"] == "東大阪"]
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for mid in ("206", "210", "209", "207"):  # 208 は画像なし
                (d / f"{mid}_lid.jpeg").write_bytes(b"x")
            html = MODULE.card_thumbs_html(records, DURATIONS["entries"][0], d)
            self.assertEqual(
                re.findall(r'src="/manhole/image/(\d+)_lid\.jpeg"', html), ["206", "210", "209", "207"]
            )
            self.assertIn('loading="lazy"', html)
            self.assertNotRegex(html, r'alt="[^"]+"')
            self.assertIn("+1", html)  # 画像の無い 208 は「+1」に入る
            self.assertEqual(MODULE.card_thumbs_html(records, None, Path(tmp) / "none"), "")
            (d / "210_lid.jpeg").unlink()
            numbered = MODULE.card_thumbs_html(records, DURATIONS["entries"][0], d)
            self.assertEqual(re.findall(r"<b>([0-9]+)</b>", numbered), ["1", "3", "4"])
            many = [_record(str(100 + i), "吹田", 34.76 + i * 0.001, 135.52) for i in range(8)]
            for r in many:
                (d / f"{r['id']}_lid.jpeg").write_bytes(b"x")
            html = MODULE.card_thumbs_html(many, None, d)
            self.assertEqual(html.count("<img"), MODULE.CARD_THUMB_LIMIT)
            self.assertIn("+2", html)

    def test_trips_by_manhole_gives_each_stop_its_own_area_only(self) -> None:
        trips = MODULE.trips_by_manhole(RECORDS, AREAS, DURATIONS)
        osaka = trips["206"]
        self.assertIs(trips["208"], osaka)
        self.assertEqual([r["id"] for r in osaka["route"]], ["206", "210", "209", "207", "208"])
        self.assertEqual(osaka["path"], "/trip/higashiosaka/")
        self.assertIn("たいてい1時間20分〜2時間半ほど", osaka["text"])
        self.assertNotIn("148", [r["id"] for r in osaka["route"]])  # 斑鳩は混ぜない
        self.assertIn("目安はまだありません", trips["148"]["text"])
        self.assertNotIn("1", trips)  # エリアに入っていない蓋

    def test_prefecture_page_links_to_its_trips_without_repeating(self) -> None:
        trips = [("能登半島", "/trip/noto/", 6, ""), ("上野", "/trip/ueno/", 2, "約5分")]
        html = PREF._trip_links_html("石川県", trips)
        self.assertIn("石川県のポケふた旅", html)
        self.assertIn('href="/trip/noto/"', html)
        self.assertEqual(PREF._trip_links_html("石川県", trips[:1], 'x href="/trip/noto/" y'), "")
        self.assertEqual(PREF._trip_links_html("石川県", None), "")

    def test_access_section_is_one_line_each_and_https_only(self):
        area = {**AREAS[0], "access": {
            "train": "荒本駅から徒歩5分の市役所スタート",
            "parking": [{"name": "花園中央公園駐車場", "kind": "公共", "fee": "有料", "note": "30分まで無料"}],
            "sources": [{"label": "公式", "url": "https://example.jp/"}, {"label": "x", "url": "javascript:alert(1)"}],
            "checked_on": "2026-10-11",
        }}
        html = MODULE._access_html(area)
        self.assertIn("🚃 電車</strong> 荒本駅から徒歩5分の市役所スタート", html)
        self.assertIn("花園中央公園駐車場（公共・有料・30分まで無料）", html)
        self.assertIn('href="https://example.jp/"', html)
        self.assertNotIn("javascript:", html)
        self.assertEqual(MODULE._access_html(AREAS[1]), "")
        car_only = MODULE._access_html({**AREAS[1], "access": {"car": "島内は車で回る"}})
        self.assertIn("🚗 車</strong> 島内は車で回る", car_only)
        self.assertNotIn("🚃", car_only)
        boat = MODULE._access_html({**AREAS[1], "access": {"boat": "連絡船で片道約10分", "note": "最終便に注意"}})
        self.assertIn("⛴ 船</strong> 連絡船で片道約10分", boat)
        self.assertIn("⚠ 注意</strong> 最終便に注意", boat)

    def test_plans_section_is_one_line_each_and_https_only(self):
        html = MODULE._plans_html({"plans": {
            "heading": "宇治の観光もするなら",
            "items": [{"title": "午前に入館するなら", "text": "<b>先に</b>ミュージアム"}, {"title": "空", "text": ""}],
            "sources": [{"label": "平等院", "url": "https://www.byodoin.or.jp/guide/"},
                        {"label": "http", "url": "http://example.com/"}],
            "checked_on": "2026-11-09",
        }})
        self.assertIn('<h2 id="plans-heading">宇治の観光もするなら</h2>', html)
        self.assertIn("&lt;b&gt;先に&lt;/b&gt;", html)
        self.assertEqual(html.count("<li>"), 1)
        self.assertIn("https://www.byodoin.or.jp/guide/", html)
        self.assertNotIn("http://example.com/", html)
        self.assertEqual(MODULE._plans_html({}), "")

    def test_mode_label_overrides_distance_based_mode(self):
        records = [_record("a", "a", 35, 135), _record("b", "a", 35.03, 135)]
        self.assertEqual(VD.mode_label({}, records), "バス・自転車")
        self.assertEqual(VD.mode_label({"mode_label": "徒歩＋船"}, records), "徒歩＋船")


class HeroSelectionTest(unittest.TestCase):
    def render(self, specs):
        areas, entries = [], []
        for slug, mode, measured in specs:
            # 距離による実際の移動手段判定を使う。
            gap = {"walk": .001, "bus": .03, "car": .2}[mode]
            records = [_record(f"{slug}-1", slug, 35, 135),
                       _record(f"{slug}-2", slug, 35 + gap, 135)]
            self.assertEqual(VD.travel_mode(records), mode)
            ids = [r["id"] for r in records]
            areas.append(({"slug": slug, "name": slug, "prefecture": "大阪府",
                           "manhole_ids": ids}, records))
            if measured:
                entries.append({"manhole_ids": ids, "p25_minutes": 20, "p75_minutes": 40})
        # 登録順と人気順を変え、人気順が同一モード内で維持されることも検証する。
        html = MODULE.build_index_page(list(reversed(areas)), {"entries": entries}, [])
        hero = html[html.index('<header class="hero">'):html.index("</header>")]
        return html, re.findall(r'data-destination="([^"]+)"', hero)

    def test_walks_precede_bus_and_cars_stay_in_the_regular_list(self):
        html, picks = self.render([
            ("awaji", "car", True), ("bus", "bus", True),
            ("hachinohe", "car", True), ("walk-a", "walk", True),
            ("walk-b", "walk", True), ("walk-c", "walk", True),
            ("walk-d", "walk", True), ("pending", "walk", False),
        ])
        self.assertEqual(picks, ["walk-a", "walk-b", "walk-c"])
        start = html.index('<section aria-labelledby="measured-heading">')
        regular = html[start:html.index('</section>', start)]
        for slug in ["awaji", "hachinohe", "bus", "walk-a", "walk-d"]:
            self.assertIn(f'href="/trip/{slug}/"', regular)
        self.assertNotIn('href="/trip/pending/"', regular)
        self.assertIn('href="/trip/pending/"', html[html.index('id="pending-heading"'):])

    def test_regular_list_orders_walk_bus_car_keeping_popularity(self):
        html, _ = self.render([
            ("car-a", "car", True), ("bus-a", "bus", True), ("walk-a", "walk", True),
            ("car-b", "car", True), ("walk-b", "walk", True), ("bus-b", "bus", True),
            ("pend-car", "car", False), ("pend-walk", "walk", False),
        ])
        start = html.index('<section aria-labelledby="measured-heading">')
        regular = html[start:html.index('</section>', start)]
        self.assertEqual(re.findall(r'href="/trip/([^/]+)/"', regular),
                         ["walk-a", "walk-b", "bus-a", "bus-b", "car-a", "car-b"])
        pending = html[html.index('id="pending-heading"'):]
        self.assertEqual(re.findall(r'href="/trip/([^/]+)/"', pending)[:2], ["pend-walk", "pend-car"])

    def test_bus_fills_available_slots_after_walks(self):
        _, picks = self.render([
            ("bus-a", "bus", True), ("car", "car", True),
            ("walk", "walk", True), ("bus-b", "bus", True),
        ])
        self.assertEqual(picks, ["walk", "bus-a", "bus-b"])

    def test_hero_wraps_and_never_uses_the_municipality_carousel(self):
        html, _ = self.render([("walk", "walk", True)])
        self.assertNotIn('class="hero-picks hero-picks--scroll"', html)
        # 1列に積まれる幅では2枚まで
        self.assertIn(".hero-pick:nth-child(n+3) { display: none; }", MODULE.TRIP_CSS)

    def test_index_hero_goes_straight_to_the_cards(self):
        """一覧の冒頭は見出し・答えの1文・カードだけ。ラベル・番号の説明・イラストは置かない（2026-12-29）。"""
        html, _ = self.render([("walk", "walk", True)])
        hero = html[html.index('<header class="hero">'):html.index("</header>")]
        self.assertIn("<h1>ポケふたの回り方</h1>", hero)
        self.assertNotIn("hero-kicker", hero)
        self.assertNotIn("地図の番号", hero)
        self.assertNotIn("<img", hero.split('<p class="hero-answer">')[0])
        # 下タブ・パンくず・ヘッダーで戻れるので、ページ末の「全国マップへ戻る」も置かない
        self.assertNotIn("全国マップへ戻る", html)

    def test_no_eligible_areas_omits_hero_cards(self):
        for specs in [[], [("car", "car", True)], [("pending", "walk", False)]]:
            with self.subTest(specs=specs):
                html, picks = self.render(specs)
                self.assertEqual(picks, [])
                self.assertNotIn('<div class="hero-picks">', html)


class GenerateTest(unittest.TestCase):
    def test_pages_index_and_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            pages = MODULE.generate_all(RECORDS, AREAS, DURATIONS, {}, {}, out)
            self.assertEqual([a["slug"] for a in pages], ["higashiosaka", "ikaruga"])
            self.assertFalse((out / "preview").exists())
            area = (out / "higashiosaka" / "index.html").read_text(encoding="utf-8")
            self.assertIn("東大阪のポケふた5枚を回る", area)
            self.assertIn("約1時間20分〜2時間半", area)
            self.assertIn("人気のルート", area)
            cards = area[area.index('id="manhole-list"'):]
            ids = re.findall(r'id="manhole-(\d+)"', cards)
            self.assertEqual(ids[:5], ["206", "210", "209", "207", "208"])  # 「回るポケふた」も回る順
            # 地図のピンにも回る順番と同じ番号を付ける
            points = re.search(r"const points = (\[.*?\]);", area, re.S).group(1)
            orders = re.findall(r'"id": "(\d+)".*?"order": (\d+)', points, re.S)
            self.assertEqual(orders, [("206", "1"), ("210", "2"), ("209", "3"), ("207", "4"), ("208", "5")])
            self.assertIn(".map-order", area)
            self.assertIn('href="/trip/ikaruga/"', area)  # あわせて回るなら
            self.assertIn('"@type": "TouristTrip"', area)
            ikaruga = (out / "ikaruga" / "index.html").read_text(encoding="utf-8")
            self.assertIn("所要時間は未掲載", ikaruga)
            index = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn("エリア別のルートと所要時間", index)
            self.assertIn("その他のエリア", index)
            self.assertIn("吹田市", index)
            # ヒーローには時間の目安があるエリアだけをカードで出す（まだのエリアは出さない）
            hero = index[index.index('<header class="hero">'):index.index("</header>")]
            self.assertIn('href="/trip/higashiosaka/"', hero)
            self.assertIn('data-surface="trip_hero"', hero)
            self.assertNotIn("/trip/ikaruga/", hero)
            self.assertIn("PokefutaAnalytics.bindClickTracking(", area)
            self.assertNotRegex(area + index, r"\d+人")


class LinkTest(unittest.TestCase):
    def test_duration_text_links_to_the_trip_page(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "d.json"
            a = Path(tmp) / "a.json"
            d.write_text(json.dumps(DURATIONS), encoding="utf-8")
            a.write_text(json.dumps({"areas": AREAS}), encoding="utf-8")
            durations = VD.load_durations(d, a)
        records = [r for r in RECORDS if r["city"] == "東大阪"]
        self.assertIn('href="/trip/higashiosaka/"', VD.duration_html(records, durations))
        self.assertNotIn("/trip/", VD.duration_html(records, DURATIONS))

    def test_sitemap_lists_trip_pages(self) -> None:
        paths = MODULE.page_paths(RECORDS, AREAS)
        self.assertEqual(paths, ["/trip/", "/trip/higashiosaka/", "/trip/ikaruga/"])
        xml = SITEMAP.build_sitemap(["206"], trip_paths=paths)
        self.assertIn("https://data.pokefuta.com/trip/higashiosaka/", xml)



class ManholePageTest(unittest.TestCase):
    def test_trip_section_replaces_next_stops(self) -> None:
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        from apps.scraper import generate_manhole_pages as PAGES
        trip = MODULE.trips_by_manhole(RECORDS, AREAS, DURATIONS)["207"]
        html = PAGES._trip_section_html(trip, "207", {})
        self.assertIn("東大阪のポケふた5枚を回る", html)
        self.assertEqual(html.count("このポケふた"), 1)
        self.assertIn("/manholes/207/", html)
        self.assertIn("href='/trip/higashiosaka/'", html)
        self.assertIn("よく回られる順番です。", html)
        self.assertEqual(html.count("次まで"), 4)  # 最後の蓋には付かない

if __name__ == "__main__":
    unittest.main()
