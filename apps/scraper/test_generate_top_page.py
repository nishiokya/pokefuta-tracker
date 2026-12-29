"""図鑑トップ（index.html）の生成ブロックの検査。

件数・都道府県一覧・写真・構造化データが生成時データから静的HTMLへ入ること、
写真はローカルミラーだけを使い、ファーストビュー外は遅延読み込みになることを見る。
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
import unittest.mock
from datetime import date
from pathlib import Path

from apps.scraper import generate_top_page as module

ROOT = Path(__file__).resolve().parents[2]
INDEX = ROOT / "apps" / "web" / "index.html"
TODAY = date(2026, 9, 26)

SHELL = """<html><head>
  <!-- home:head:start -->
  <!-- home:head:end -->
</head><body><main>
    <!-- home:hero:start -->
    <!-- home:hero:end -->
    <!-- home:newrelease:start -->
    <!-- home:newrelease:end -->
    <!-- home:photos:start -->
    <!-- home:photos:end -->
    <!-- home:gallery:start -->
    <!-- home:gallery:end -->
    <!-- home:events:start -->
    <!-- home:events:end -->
    <!-- home:pref:start -->
    <!-- home:pref:end -->
    <!-- home:pokemon:start -->
    <!-- home:pokemon:end -->
    <!-- home:trips:start -->
    <!-- home:trips:end -->
    <!-- home:tripsmore:start -->
    <!-- home:tripsmore:end -->
    <!-- home:themesmore:start -->
    <!-- home:themesmore:end -->
          <!-- tag-chips:start -->
          <a class="hub-chip" href="/tags/roadside/">keep</a>
          <!-- tag-chips:end -->
</main></body></html>
"""

# 7地方にまたがる10県・各2枚
PREFS = ["北海道", "宮城県", "東京都", "新潟県", "京都府", "鳥取県", "香川県", "福岡県", "沖縄県", "大阪府"]


def _records() -> list[dict]:
    records = []
    for i, pref in enumerate(PREFS):
        for j in range(2):
            mid = str(i * 2 + j + 1)
            records.append({
                "id": mid, "prefecture": pref, "city": "テスト", "status": "active",
                "pokemons": ["ピカチュウ"] if j == 0 else ["ラプラス", "ローカルActs"],
                "added_at": "2025-01-01T00:00:00Z", "address": f"{pref}テスト市1-1",
            })
    return records


class Fixture:
    def __init__(self, tmp: Path, *, photos: bool = True, events: list[dict] | None = None,
                 records: list[dict] | None = None, representatives: dict | None = None,
                 drop_photos: tuple[str, ...] = (), features: list[dict] | None = None) -> None:
        self.records = records or _records()
        # 本物の dataset/features/ に左右されないよう、特集は毎回このフォルダから読む
        self.features_dir = tmp / "features"
        self.features_dir.mkdir(exist_ok=True)
        for feature in features or []:
            (self.features_dir / f"{feature['slug']}.json").write_text(
                json.dumps(feature, ensure_ascii=False), encoding="utf-8")
        self.manholes = tmp / "pokefuta.ndjson"
        self.manholes.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in self.records), encoding="utf-8")
        self.image_dir = tmp / "image"
        self.image_dir.mkdir(exist_ok=True)
        photo_map = {}
        if photos:
            for n, record in enumerate(self.records):
                (self.image_dir / f"{record['id']}_latest.jpeg").write_bytes(b"x")
                photo_map[record["id"]] = {
                    "manhole_id": int(record["id"]),
                    "created_at": f"2026-09-{(n % 25) + 1:02d}T01:00:00+00:00",
                }
        for mid in drop_photos:  # 写真が非公開・削除になった（_latest.jpeg は残る）
            photo_map.pop(mid, None)
        self.photos = tmp / "photos.json"
        self.photos.write_text(json.dumps({"photos": photo_map}), encoding="utf-8")
        # 本物の dataset/pokemon_representatives.json に左右されないよう、指定が無ければ存在しないパスにする
        self.representatives = tmp / "representatives.json"
        if representatives is not None:
            self.representatives.write_text(
                json.dumps({"representatives": representatives}, ensure_ascii=False), encoding="utf-8")
        self.stats = tmp / "stats.json"
        self.stats.write_text(json.dumps({"posts": 1500, "public_posts": 1234, "manholes_with_photos": 15}), encoding="utf-8")
        self.events = tmp / "events.json"
        self.events.write_text(json.dumps(events or [], ensure_ascii=False), encoding="utf-8")
        self.metadata = tmp / "meta.json"
        self.metadata.write_text(json.dumps([
            {"slug": "pikachu", "form": None, "names": {"ja": "ピカチュウ"}},
            {"slug": "lapras", "form": None, "names": {"ja": "ラプラス"}},
        ], ensure_ascii=False), encoding="utf-8")

    def data(self, today: date = TODAY) -> module.TopData:
        return module.load_data(
            self.manholes, self.photos, self.stats, self.events, self.image_dir,
            today=today, pokemon_metadata=self.metadata, representatives=self.representatives,
            features_dir=self.features_dir,
        )

    def html(self, today: date = TODAY) -> str:
        return module.apply_blocks(SHELL, self.data(today))


def _block(html: str, name: str) -> str:
    match = re.search(rf"<!-- home:{name}:start -->(.*?)<!-- home:{name}:end -->", html, re.DOTALL)
    return match.group(1) if match else ""


def _json_ld(html: str) -> dict:
    return json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL).group(1))


def _event(pref: str, title: str, start: str, end: str) -> dict:
    return {"prefecture": pref, "title": title, "start_date": start, "end_date": end, "url": "https://example.com/"}


class GeneratedHtmlTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_description_uses_real_prefecture_and_manhole_counts(self) -> None:
        html = Fixture(self.tmp).html()
        head = _block(html, "head")
        self.assertIn("全国10都道府県・20枚のポケふた", head)
        self.assertNotIn("47都道府県", head)
        self.assertIn('property="og:description"', head)
        self.assertIn('name="twitter:description"', head)
        self.assertIn("全国20枚のポケふたを、<wbr>地図と一覧から探す</h1>", html)

    def test_json_ld_describes_site_page_prefecture_list_and_breadcrumb(self) -> None:
        graph = {node["@type"]: node for node in _json_ld(Fixture(self.tmp).html())["@graph"]}
        self.assertEqual({"WebSite", "CollectionPage", "ItemList", "BreadcrumbList"}, set(graph))
        self.assertEqual({"@id": "https://data.pokefuta.com/#prefectures"}, graph["CollectionPage"]["mainEntity"])
        items = graph["ItemList"]["itemListElement"]
        self.assertEqual(10, graph["ItemList"]["numberOfItems"])
        self.assertEqual(10, len(items))
        self.assertEqual("https://data.pokefuta.com/prefectures/hokkaido/", items[0]["url"])
        self.assertEqual([1, 2], [items[0]["position"], items[1]["position"]])
        self.assertEqual(graph["CollectionPage"]["description"], module.description(Fixture(self.tmp).data()))

    def test_json_ld_cannot_close_the_script_element(self) -> None:
        records = _records()
        records[0]["prefecture"] = "北海道"
        html = Fixture(self.tmp, records=records).html()
        ld = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL).group(1)
        self.assertNotIn("</", ld)

    def test_hero_has_two_mobile_manhole_photos(self) -> None:
        """スマホ導入部にピカチュウとヤドンを出す（PC は大地図）。"""
        records = _records()
        records[0]["id"], records[1]["id"] = "23", "28"
        fixture = Fixture(self.tmp, records=records)
        for mid in ("23", "28"):
            (fixture.image_dir / f"{mid}_lid.jpeg").write_bytes(b"x")
        hero = _block(fixture.html(), "hero")
        self.assertEqual(2, hero.count("<img"))
        for mid in ("23", "28"):
            self.assertIn(f'href="manholes/{mid}/"', hero)
            self.assertIn(f"/{mid}_lid.jpeg", hero)
        self.assertEqual(2, hero.count('loading="eager"'))
        self.assertNotIn("home-mosaic", hero)
        self.assertNotIn("click_hero_photo", hero)
        self.assertIn('class="home-hero" id="home-hero"', hero)
        for label in ("地図で探す", "都道府県から探す", "ポケモンから探す"):
            self.assertIn(label, hero)
        self.assertIn('href="map.html"', hero)

    def test_hero_portraits_fall_back_without_lid(self) -> None:
        records = _records()
        records[0]["id"], records[1]["id"] = "23", "28"
        hero = _block(Fixture(self.tmp, records=records).html(), "hero")
        for mid in ("23", "28"):
            self.assertIn(f'src="manhole/image/{mid}_latest.jpeg"', hero)
        self.assertNotIn("_lid", hero)
        self.assertEqual(2, hero.count('width="720" height="720"'))

    def test_hero_portraits_skip_nonpublic_or_missing_photos(self) -> None:
        records = _records()
        records[0]["id"], records[1]["id"] = "23", "28"
        fixture = Fixture(self.tmp, records=records, drop_photos=("23",))
        (fixture.image_dir / "23_lid.jpeg").write_bytes(b"x")
        hero = _block(fixture.html(), "hero")
        self.assertNotIn('href="manholes/23/"', hero)
        self.assertIn('href="manholes/28/"', hero)
        (fixture.image_dir / "28_latest.jpeg").unlink()
        hero = _block(fixture.html(), "hero")
        self.assertNotIn("home-hero__portraits", hero)
        self.assertNotIn("<img", hero)

    def test_hero_photo_count_excludes_private_posts(self) -> None:
        hero = _block(Fixture(self.tmp).html(), "hero")
        self.assertIn("<dd>1,234</dd>", hero)
        self.assertNotIn("1,500", hero)

    def test_desktop_map_has_prefecture_count_pins(self) -> None:
        records = _records()
        records[0]["installed"] = False  # 北海道は1枚に減る
        hero = _block(Fixture(self.tmp, records=records).html(), "hero")
        self.assertIn('id="home-map-wrap"', hero)
        self.assertIn('id="home-map"', hero)
        payload = json.loads(re.search(r'<script type="application/json" id="home-map-data">(.*?)</script>', hero).group(1))
        pins = {pin["prefecture"]: pin for pin in payload["pins"]}
        self.assertEqual(10, len(pins))
        self.assertEqual(1, pins["北海道"]["count"])
        self.assertEqual(2, pins["東京都"]["count"])
        self.assertEqual("東京", pins["東京都"]["label"])
        self.assertEqual("北海道", pins["北海道"]["label"])
        self.assertEqual((35.7, 139.7), (pins["東京都"]["lat"], pins["東京都"]["lng"]))
        self.assertIn("地図で見る", pins["東京都"]["title"])
        cta = re.search(r'<a class="home-map__cta" href="map.html" onclick="([^"]+)">([^<]+)</a>', hero)
        self.assertIsNotNone(cta)
        self.assertIn("click_map_gateway", cta.group(1))
        self.assertIn("surface:'top_map_hero'", cta.group(1))
        self.assertIn("地図を全画面で開く", cta.group(2))
        self.assertIn("© OpenStreetMap contributors", hero)
        # 現在地から探すはスマホのヒーローの先頭だけ。PC の大地図には位置情報の導線を置かない
        big_map = re.search(r'<div class="home-map" id="home-map-wrap">.*?</script></div>', hero, re.DOTALL).group(0)
        self.assertNotIn("near=me", big_map)
        near = re.search(r'<a class="home-quick__link home-quick__link--primary home-quick__link--near" href="map.html\?near=me" onclick="([^"]+)">([^<]+)</a>', hero)
        self.assertIsNotNone(near)
        self.assertIn("way:'nearby'", near.group(1))
        self.assertIn("現在地から近いポケふたを探す", near.group(2))
        self.assertLess(hero.index("home-quick__link--near"), hero.index("home-quick__link--map"))

    def test_map_data_cannot_close_the_script_element(self) -> None:
        payload = module.map_block(
            Fixture(self.tmp).data(),
            pins=[{"prefecture": "</script><b>", "label": "x", "title": "x", "count": 1, "lat": 0, "lng": 0}],
            aria="a", cta="c", cta_href="map.html",
        )
        self.assertNotIn("</script><b>", payload)

    def test_gallery_is_lazy_and_spread_across_regions(self) -> None:
        html = Fixture(self.tmp).html()
        gallery = _block(html, "photos")
        imgs = re.findall(r"<img [^>]+>", gallery)
        self.assertEqual(module.GALLERY_PHOTO_LIMIT, len(imgs))
        self.assertTrue(all('loading="lazy"' in img and 'decoding="async"' in img for img in imgs))
        hero_ids = set(re.findall(r'href="manholes/(\d+)/"', _block(html, "hero")))
        gallery_ids = re.findall(r'href="manholes/(\d+)/"', gallery)
        self.assertFalse(hero_ids & set(gallery_ids))
        self.assertEqual(len(gallery_ids), len(set(gallery_ids)))
        prefs = re.findall(r'<span class="home-gallery__cap"><b>[^<]*</b><span>(\S+) ', gallery)
        regions = {module.REGION_OF[p] for p in prefs}
        self.assertGreaterEqual(len(regions), 6)
        self.assertIn("https://pokefuta.com/upload?from=data", gallery)

    def test_every_image_is_a_local_mirror_with_size_and_alt(self) -> None:
        html = Fixture(self.tmp).html()
        imgs = re.findall(r"<img [^>]+>", html)
        photos = imgs
        self.assertTrue(photos)
        for img in photos:
            with self.subTest(img=img):
                self.assertRegex(img, r'src="manhole/image/\d+_latest\.jpeg"')
                self.assertIn('width="720"', img)
                self.assertIn('height="720"', img)
                self.assertRegex(img, r'alt="[^"]+"')

    def test_photos_without_local_mirror_are_skipped(self) -> None:
        fixture = Fixture(self.tmp)
        for path in fixture.image_dir.glob("*.jpeg"):
            if path.name != "1_latest.jpeg":
                path.unlink()
        photos = fixture.data().photos
        self.assertEqual(["1"], [p.manhole_id for p in photos])

    def test_events_show_three_then_fold_the_rest_and_drop_finished_ones(self) -> None:
        events = [
            _event("北海道", "終わったイベント", "2026-01-01", "2026-09-25"),
            _event("宮城県", "A", "2026-08-01", "2026-12-31"),
            _event("東京都", "B", "2026-08-01", "2026-10-31"),
            _event("京都府", "C", "2026-10-10", "2027-01-31"),
            _event("福岡県", "D", "2026-07-01", "2027-03-31"),
            _event("不明県", "E", "2026-07-01", "2027-03-31"),
        ]
        block = _block(Fixture(self.tmp, events=events).html(), "events")
        self.assertNotIn("終わったイベント", block)
        self.assertNotIn(">E<", block)
        # 開催中を終了が近い順に、まもなく開催は後ろ。全件を1つの一覧に出し、4件目以降はスマホだけ畳む
        self.assertEqual(["B", "A", "D", "C"], re.findall(r'home-event__copy"><b>([^<]+)</b>', block))
        extra = re.findall(r'<li class="home-event[^"]*is-extra[^"]*"', block)
        self.assertEqual(1, len(extra))
        self.assertIn("すべて見る（全4件）", block)
        self.assertIn("is-upcoming", block)
        self.assertIn('data-end="2026-10-31"', block)
        self.assertIn('href="prefectures/tokyo/"', block)

    def test_no_events_means_no_section(self) -> None:
        html = Fixture(self.tmp).html()
        self.assertNotIn("home-events", html)
        self.assertEqual("\n    ", _block(html, "events"))

    def test_event_titles_are_escaped(self) -> None:
        events = [_event("東京都", "<script>alert(1)</script>", "2026-08-01", "2026-12-31")]
        block = _block(Fixture(self.tmp, events=events).html(), "events")
        self.assertNotIn("<script>", block)
        self.assertIn("&lt;script&gt;", block)

    def test_event_shows_the_pokemon_in_its_title(self) -> None:
        events = [_event("東京都", "東京都×ラプラス スタンプラリー", "2026-08-01", "2026-12-31")]
        fixture = Fixture(self.tmp, events=events)
        block = _block(fixture.html(), "events")
        self.assertIn('class="home-event has-img"', block)
        self.assertIn('src="manhole/image/6_latest.jpeg"', block)
        self.assertIn('alt="ラプラスのポケふた（東京都テスト）"', block)
        # 蓋の切り出しがあれば小さい方を使う
        (fixture.image_dir / "6_lid.jpeg").write_bytes(b"x")
        block = _block(fixture.html(), "events")
        self.assertIn('src="manhole/image/6_lid.jpeg"', block)
        self.assertIn('width="360" height="360"', block)

    def test_event_prefers_the_representative_only_inside_its_prefecture(self) -> None:
        events = [_event("東京都", "ピカチュウと巡る東京", "2026-08-01", "2026-12-31")]
        # 代表（北海道の1番）は県外なので、県内のピカチュウ（5番）を使う
        block = _block(Fixture(self.tmp, events=events, representatives={"ピカチュウ": 1}).html(), "events")
        self.assertIn('src="manhole/image/5_latest.jpeg"', block)

    def test_event_without_a_known_pokemon_has_no_photo(self) -> None:
        events = [_event("東京都", "東京スタンプラリー", "2026-08-01", "2026-12-31")]
        block = _block(Fixture(self.tmp, events=events).html(), "events")
        self.assertNotIn("<img", block)
        self.assertNotIn("has-img", block)

    def test_trips_pick_the_largest_and_longest_areas(self) -> None:
        trips = [
            {"slug": "a", "name": "A", "prefecture": "東京都", "path": "trip/a/", "count": 3, "minutes": 30,
             "time": "約30分", "mode": "徒歩", "thumbs": ""},
        ]
        data = Fixture(self.tmp).data()
        data.trips = trips
        block = module.render_trips(data)
        self.assertIn('href="trip/a/"', block)
        self.assertIn("A 3枚", block)
        self.assertIn("約30分", block)
        self.assertIn("surface:'top_hub_trip'", block)
        data.trips = []
        self.assertEqual("", module.render_trips(data))

    def test_prefecture_list_link_sits_beside_the_heading(self) -> None:
        block = _block(Fixture(self.tmp).html(), "pref")
        self.assertIn('home-section__head', block)
        self.assertIn("都道府県一覧 47都道府県", block)
        self.assertNotIn("47都道府県の一覧ページへ", block)

    def test_trip_thumbs_stop_at_four_and_count_the_rest(self) -> None:
        fixture = Fixture(self.tmp)
        route = fixture.records[:6]
        html = module.trip_thumbs_html(route, fixture.image_dir)
        self.assertEqual(4, html.count("<img"))
        self.assertIn(">+2</span>", html)
        self.assertNotIn("+", module.trip_thumbs_html(route[:4], fixture.image_dir))

    def test_purpose_lists_link_with_their_counts(self) -> None:
        data = Fixture(self.tmp).data()
        data.trip_total = 9
        self.assertIn("1日で回るルート一覧 9ルート", module.render_tripsmore(data))
        self.assertIn('href="trip/"', module.render_tripsmore(data))
        self.assertEqual("", module.render_themesmore(data))  # テーマのついた蓋が無い
        data.tag_counts = {slug: 100 for slug in data.tag_meta.public_slugs()[:3]}
        themes = module.render_themesmore(data)
        self.assertIn('href="map.html?view=theme"', themes)
        self.assertIn("テーマ一覧 3テーマ", themes)
        data.trip_total = 0
        self.assertEqual("", module.render_tripsmore(data))

    def test_trips_match_the_trip_page_hero(self) -> None:
        """トップの「1日で回るルート」は /trip/ のヒーローと同じおすすめ順（先頭3件が同じエリア）。"""
        from apps.scraper import generate_trip_pages as trip

        trips, total = module.build_trips(
            module.load_records(module.DEFAULT_MANHOLES), module.DEFAULT_TRIP_AREAS,
            module.DEFAULT_DURATIONS, module.DEFAULT_IMAGE_DIR,
        )
        self.assertLessEqual(len(trips), module.TRIP_LIMIT)
        self.assertGreaterEqual(total, len(trips))
        self.assertTrue(all(t["time"] and t["path"].startswith("trip/") for t in trips))
        html = trip.build_index_page(
            *self._trip_index_args(trip)
        )
        hero = html[html.index('<header class="hero">'):html.index("</header>")]
        hero_slugs = re.findall(r'data-surface="trip_hero" data-destination="([^"]+)"', hero)
        self.assertTrue(hero_slugs)
        self.assertEqual(hero_slugs, [t["slug"] for t in trips][:len(hero_slugs)])

    def _trip_index_args(self, trip):
        records = module.load_records(module.DEFAULT_MANHOLES)
        by_id = {str(r.get("id", "")): r for r in records}
        durations = trip.load_durations(module.DEFAULT_DURATIONS, module.DEFAULT_TRIP_AREAS)
        areas = [(a, rs) for a in trip.load_trip_areas(module.DEFAULT_TRIP_AREAS)
                 if (rs := module.area_records(a, by_id)) is not None]
        return areas, durations, []

    def test_prefecture_list_separates_installed_and_empty_prefectures(self) -> None:
        block = _block(Fixture(self.tmp).html(), "pref")
        installed = re.findall(r'<span class="home-pref__name">([^<]+)</span>', block)
        self.assertEqual(10, len(installed))
        self.assertIn("47都道府県のうち10都道府県", block)
        note = re.search(r'<p class="home-pref-note">(.*?)</p>', block).group(1)
        self.assertIn("37県", note)
        self.assertIn('href="prefectures/gunma/"', note)
        self.assertNotIn("北海道", note)
        self.assertIn("2026年9月時点", note)
        self.assertIn("北海道・東北", block)
        self.assertIn('href="prefectures/"', block)
        # 市区町村ランキングへの導線は「目的から探す」の市区町村チップへ移した
        self.assertNotIn("municipalities/", block)

    def test_provisional_lids_put_their_prefecture_in_the_list_but_not_the_totals(self) -> None:
        # 公式が0枚の群馬（仮番号だけ）を「設置されていません」と書かず、一覧と地図ピンに出す
        import dataclasses
        record = {"id": "9001", "prefecture": "群馬県", "city": "渋川", "status": "active", "provisional": True,
                  "pokemons": ["サンダー"], "added_at": "2026-09-20T00:00:00Z"}
        data = dataclasses.replace(Fixture(self.tmp).data(), provisional=[record])
        block = _block(module.apply_blocks(SHELL, data), "pref")
        installed = re.findall(r'<span class="home-pref__name">([^<]+)</span>', block)
        self.assertIn("群馬県", installed)
        self.assertIn("47都道府県のうち10都道府県", block)
        note = re.search(r'<p class="home-pref-note">(.*?)</p>', block).group(1)
        self.assertIn("36県", note)
        self.assertNotIn("gunma", note)
        self.assertIn("群馬県", [pin["prefecture"] for pin in module.map_pins(data)])

    def test_new_releases_only_appear_when_recent(self) -> None:
        self.assertNotIn("home-newrelease", Fixture(self.tmp).html())
        records = _records()
        records[0]["added_at"] = "2026-09-20T00:00:00Z"
        block = _block(Fixture(self.tmp, records=records).html(), "newrelease")
        self.assertIn("新作ポケふた", block)
        self.assertIn('href="manholes/1/"', block)

    def test_new_release_images_and_photo_wanted_states(self) -> None:
        records = _records()
        for record in records[:4]:
            record["added_at"] = "2026-09-20T00:00:00Z"
        fixture = Fixture(self.tmp, records=records, drop_photos=("3",))
        (fixture.image_dir / "1_lid.jpeg").write_bytes(b"x")
        (fixture.image_dir / "4_latest.jpeg").unlink()

        block = _block(fixture.html(), "newrelease")
        cards = dict(re.findall(r'href="manholes/(\d+)/".*?>(.*?)</a>', block))
        self.assertIn('src="manhole/image/1_lid.jpeg"', cards["1"])
        self.assertIn('srcset="manhole/image/1_lid_180.webp 180w"', cards["1"])
        self.assertIn('src="manhole/image/2_latest.jpeg"', cards["2"])
        for mid in ("1", "2"):
            self.assertNotIn("写真募集中", cards[mid])
        for mid in ("3", "4"):
            self.assertIn("写真募集中", cards[mid])
            self.assertIn('class="home-newrel__placeholder"', cards[mid])
            self.assertNotIn("<img", cards[mid])

    def test_new_release_shows_verified_provisional_image(self) -> None:
        fixture = Fixture(self.tmp)
        provisional = self.tmp / "provisional.ndjson"
        record = {**fixture.records[0], "id": "9001", "provisional": True, "added_at": "2026-09-20T00:00:00Z"}
        provisional.write_text(json.dumps(record), encoding="utf-8")
        (fixture.image_dir / "9001_lid.jpeg").write_bytes(b"x")
        data = module.load_data(
            fixture.manholes, fixture.photos, fixture.stats, fixture.events, fixture.image_dir,
            today=TODAY, features_dir=fixture.features_dir, provisional=provisional,
        )
        block = module.render_newrelease(data)
        self.assertIn('href="manholes/9001/"', block)
        self.assertIn('src="manhole/image/9001_lid.jpeg"', block)

    def test_features_get_a_banner_while_highlighted_and_a_permanent_index_link(self) -> None:
        feature = {"slug": "okinawa-test", "title": "沖縄にポケふたが増えます", "published": "2026-09-01",
                   "highlight_until": "2026-10-31", "manholes": [{"id": "1"}]}
        block = _block(Fixture(self.tmp, features=[feature]).html(), "newrelease")
        self.assertIn("ポケふた特集", block)
        self.assertIn('href="features/okinawa-test/"', block)
        self.assertIn('href="features/"', block)
        hero = _block(Fixture(self.tmp, features=[feature]).html(), "hero")
        self.assertEqual(hero.count('class="home-hero-feature"'), 1)
        self.assertLess(hero.index('class="home-quick"'), hero.index('class="home-hero-feature"'))
        self.assertIn("surface:'top_hero'", hero)
        # 帯の期間が終わっても、特集一覧への導線は残す
        later = _block(Fixture(self.tmp, features=[feature]).html(date(2026, 11, 1)), "newrelease")
        self.assertNotIn('href="features/okinawa-test/"', later)
        self.assertNotIn("home-hero-feature", _block(Fixture(self.tmp, features=[feature]).html(date(2026, 11, 1)), "hero"))
        self.assertIn('href="features/"', later)

    def test_feature_banner_shows_a_lid_image(self) -> None:
        feature = {"slug": "okinawa-test", "title": "沖縄にポケふたが増えます", "published": "2026-09-01",
                   "highlight_until": "2026-10-31", "manholes": [{"id": "1"}]}
        block = _block(Fixture(self.tmp, features=[feature]).html(), "newrelease")
        banner = re.search(r'<a class="home-feature".*?</a>', block).group(0)
        self.assertIn('class="home-feature__img"', banner)
        self.assertIn('src="/manhole/image/1_latest.jpeg"', banner)
        # 写真が1枚も無ければ帯は文字だけ
        bare_dir = self.tmp / "bare"
        bare_dir.mkdir()
        bare = _block(Fixture(bare_dir, features=[feature], photos=False).html(), "newrelease")
        self.assertNotIn("home-feature__img", bare)
        self.assertIn("沖縄にポケふたが増えます", bare)
        # 写真が非公開・削除になった（_latest.jpeg は残る）蓋は出さない
        gone_dir = self.tmp / "gone"
        gone_dir.mkdir()
        gone = _block(Fixture(gone_dir, features=[feature], drop_photos=("1",)).html(), "newrelease")
        self.assertNotIn("home-feature__img", gone)

    def test_feature_image_falls_back_to_provisional_then_prefecture_lids(self) -> None:
        image_dir = self.tmp / "img"
        image_dir.mkdir()
        for mid in ("10", "9001", "30"):
            (image_dir / f"{mid}_latest.jpeg").write_bytes(b"x")
        (image_dir / "30_lid.jpeg").write_bytes(b"x")
        records = [
            {"id": "10", "prefecture": "群馬県", "added_at": "2020-01-01"},
            {"id": "30", "prefecture": "沖縄県", "added_at": "2024-01-01"},
            {"id": "31", "prefecture": "沖縄県", "added_at": "2026-01-01"},  # 写真なし
        ]
        provisional = [{"id": "9001", "prefecture": "群馬県", "added_at": "2026-10-28"}]
        public = {"10", "30"}
        # 載せた蓋（設置前で写真なし）→ 同じ県の仮番号
        gunma = {"prefecture": "群馬県", "records": [{"id": "99"}]}
        self.assertEqual("/manhole/image/9001_latest.jpeg",
                         module.feature_image(gunma, provisional, records, image_dir, public))
        # 仮番号も無い県は、設置済みで写真のある新しい蓋（_lid を優先）
        okinawa = {"prefecture": "沖縄県", "records": []}
        self.assertEqual("/manhole/image/30_lid.jpeg",
                         module.feature_image(okinawa, provisional, records, image_dir, public))
        self.assertEqual("", module.feature_image({"records": []}, provisional, records, image_dir, public))
        # 写真が非公開・削除になった蓋は、_latest/_lid が手元に残っていても出さない
        self.assertEqual("", module.feature_image(okinawa, provisional, records, image_dir, {"10"}))
        self.assertEqual("/manhole/image/9001_latest.jpeg",
                         module.feature_image({"prefecture": "群馬県", "records": [{"id": "10"}]},
                                              provisional, records, image_dir, set()))

    def test_hero_groups_new_features_by_prefecture_and_links_to_the_new_list(self) -> None:
        """新作特集が2県以上あるときは、古い順に県名を並べた1行にまとめて特集一覧の新作欄へ。"""
        features = [
            {"slug": "gunma-test", "title": "群馬", "published": "2026-10-23", "prefecture": "群馬県",
             "highlight_until": "2026-12-31", "manholes": []},
            {"slug": "kochi-test", "title": "高知", "published": "2026-10-22", "prefecture": "高知県",
             "highlight_until": "2026-12-31", "manholes": [{"id": "1"}]},
            {"slug": "okinawa-test", "title": "沖縄", "published": "2026-10-16", "prefecture": "沖縄県",
             "highlight_until": "2027-01-31", "manholes": [{"id": "1"}]},
        ]
        hero = _block(Fixture(self.tmp, features=features).html(date(2026, 10, 23)), "hero")
        self.assertEqual(hero.count('class="home-hero-feature"'), 1)
        self.assertIn("沖縄・高知・群馬に新しいポケふた", hero)
        self.assertIn('href="features/#new"', hero)
        self.assertIn("feature:'new_list'", hero)

    def test_popular_pokemon_follow_the_pokemon_page_index(self) -> None:
        block = _block(Fixture(self.tmp).html(), "pokemon")
        self.assertIn('href="pokemon/pikachu/"', block)
        self.assertIn('href="pokemon/lapras/"', block)
        self.assertIn(">10枚</span>", block)
        self.assertNotIn("ローカルActs", block)
        self.assertIn('href="pokemon/"', block)

    def test_featured_pokemon_follow_the_pokemon_index_order_and_skip_single_lids(self) -> None:
        """トップの「人気のポケモン」は /pokemon/ の人気・代表と同じ順。設置の多さでは並べず、1枚だけは出さない。"""
        entry = module.PokemonEntry
        entries = [
            entry("ラッキー", "chansey", [str(i) for i in range(40)], ""),
            entry("ラプラス", "lapras", ["1", "2", "3"], ""),
            entry("イーブイ", "eevee", ["4", "5"], ""),
            entry("ピカチュウ", "pikachu", ["6", "7"], ""),
            entry("ロコン", "vulpix", ["8"], ""),
            entry("ヤドン", "slowpoke", ["9", "10"], ""),
        ]
        picked = module.select_featured_pokemon(entries)
        self.assertEqual(["pikachu", "slowpoke", "lapras", "eevee"], [e.slug for e in picked])

    def test_popular_pokemon_card_uses_the_representative_photo(self) -> None:
        # ピカチュウ（1, 3, …, 19）の新しい写真は 19。人が選んだ代表 5 を優先する
        self.assertIn('manhole/image/19_latest.jpeg', _block(Fixture(self.tmp).html(), "pokemon"))
        block = _block(Fixture(self.tmp, representatives={"ピカチュウ": 5}).html(), "pokemon")
        self.assertIn('manhole/image/5_latest.jpeg', block)
        self.assertNotIn('manhole/image/19_latest.jpeg', block)

    def test_representative_without_a_public_photo_falls_back_to_newest(self) -> None:
        block = _block(Fixture(self.tmp, representatives={"ピカチュウ": 5}, drop_photos=("5",)).html(), "pokemon")
        self.assertNotIn('manhole/image/5_latest.jpeg', block)
        self.assertIn('manhole/image/19_latest.jpeg', block)

    def test_apply_is_idempotent_and_leaves_tag_chips_alone(self) -> None:
        data = Fixture(self.tmp).data()
        once = module.apply_blocks(SHELL, data)
        self.assertEqual(once, module.apply_blocks(once, data))
        self.assertIn('<a class="hub-chip" href="/tags/roadside/">keep</a>', once)

    def test_uninstalled_manholes_are_not_counted(self) -> None:
        """installed: false（設置前）は都道府県ページと同じく件数に入れない。"""
        records = _records()
        records[0]["installed"] = False
        data = Fixture(self.tmp, records=records).data()
        self.assertEqual(19, data.total)
        self.assertNotIn("1", {p.manhole_id for p in data.photos})
        self.assertIn("全国10都道府県・19枚", module.description(data))

    def test_description_leads_with_photos_and_new_releases(self) -> None:
        """数だけだと AI の概要がそのまま答えるので、現地写真の数と新作の県を説明文に入れる。"""
        self.assertNotIn("新しいポケふた", module.description(Fixture(self.tmp).data()))
        feature = {"slug": "okinawa-test", "title": "沖縄にポケふたが増えます", "published": "2026-09-01",
                   "highlight_until": "2026-10-31", "prefecture": "沖縄県", "manholes": [{"id": "1"}]}
        text = module.description(Fixture(self.tmp, features=[feature]).data())
        self.assertIn("現地写真1,234枚つきの地図と一覧", text)
        self.assertIn("沖縄の新しいポケふたも掲載", text)

    def test_place_does_not_repeat_the_prefecture(self) -> None:
        """表示名が「宮崎県/五ヶ瀬町」形式でも「宮崎県 宮崎県/五ヶ瀬町」にしない。"""
        record = {"id": "9", "prefecture": "宮崎県", "city": "五ヶ瀬", "place_label": "宮崎県/五ヶ瀬町"}
        with unittest.mock.patch.object(module, "compose_display_name", return_value="宮崎県/五ヶ瀬町"):
            self.assertEqual("五ヶ瀬町", module.place_label(record))
        with unittest.mock.patch.object(module, "compose_display_name", return_value="指宿市 指宿駅前"):
            self.assertEqual("指宿市", module.place_label(record))

    def test_photo_datetime_matches_the_jst_date_shown(self) -> None:
        """UTC 15時以降の投稿は JST で翌日。表示と datetime 属性を揃える。"""
        fixture = Fixture(self.tmp)
        photos = json.loads(fixture.photos.read_text(encoding="utf-8"))
        for item in photos["photos"].values():
            item["created_at"] = "2026-09-25T16:00:00+00:00"
        fixture.photos.write_text(json.dumps(photos), encoding="utf-8")
        gallery = _block(fixture.html(), "photos")
        self.assertIn('<time datetime="2026-09-26">9月26日</time>', gallery)
        self.assertNotIn('datetime="2026-09-25"', gallery)

    def test_pokemon_cards_use_different_photos(self) -> None:
        records = _records()
        for record in records:
            record["pokemons"] = ["ピカチュウ", "ラプラス"]
        block = _block(Fixture(self.tmp, records=records).html(), "pokemon")
        srcs = re.findall(r'src="([^"]+)"', block)
        self.assertEqual(2, len(srcs))
        self.assertEqual(2, len(set(srcs)))

    def test_tracking_uses_surface(self) -> None:
        html = Fixture(self.tmp).html()
        self.assertNotRegex(html, r"trackEvent\([^)]*\bsource:")
        self.assertIn("click_top_photo", html)
        self.assertIn("click_search_way", html)

    def test_hero_quick_links_carry_destination_and_desktop_only_extras(self) -> None:
        """ヒーローの導線は GA4 登録済みの destination を持つ（way は未登録で集計に出ない）。

        テーマは PC だけ、現在地から探す（map_nearby）はスマホだけに出す。destination の値は
        2026-10 の評価（計測ノート）で使うので、変えると前後比較が分断される。
        """
        hero = _block(Fixture(self.tmp).html(), "hero")
        nav = re.search(r'<nav class="home-quick".*?</nav>', hero, re.S).group(0)
        links = re.findall(r'<a class="home-quick__link ([^"]*)" href="([^"]+)" onclick="([^"]+)"', nav)
        got = {href: (cls.strip(), re.search(r"destination:'([^']+)'", js).group(1)) for cls, href, js in links}
        self.assertEqual({
            "map.html?near=me": ("home-quick__link--primary home-quick__link--near", "map_nearby"),
            "map.html": ("home-quick__link--map", "map"),
            "#home-pref": ("", "home_pref_section"),
            "pokemon/": ("", "pokemon_index"),
            "map.html?view=theme": ("home-quick__link--desktop", "map_theme_directory"),
        }, got)
        for _, _, js in links:
            self.assertIn("surface:'top_hero_quick'", js)

    def test_hero_adds_trip_link_on_desktop_only_when_trips_exist(self) -> None:
        data = Fixture(self.tmp).data()
        data.trip_total = 10
        nav = re.search(r'<nav class="home-quick".*?</nav>', module.render_hero(data), re.S).group(0)
        self.assertIn('<a class="home-quick__link home-quick__link--desktop" href="trip/"', nav)
        self.assertIn("destination:'trip_index'", nav)
        self.assertIn("ルートから探す", nav)
        data.trip_total = 0
        self.assertNotIn('href="trip/"', module.render_hero(data))


class GalleryBlockTest(unittest.TestCase):
    """みんなのマンホール写真ギャラリー（/gallery/）の特集への入口。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _html(self, tagged: object | None) -> str:
        fixture = Fixture(self.tmp)
        path = self.tmp / "tagged.json"
        if tagged is not None:
            path.write_text(json.dumps(tagged), encoding="utf-8")
        data = module.load_data(
            fixture.manholes, fixture.photos, fixture.stats, fixture.events, fixture.image_dir,
            today=TODAY, pokemon_metadata=fixture.metadata, representatives=fixture.representatives,
            features_dir=fixture.features_dir, tagged=path,
        )
        return _block(module.apply_blocks(SHELL, data), "gallery")

    def test_cards_link_to_each_feature_with_photo_site_images(self) -> None:
        photo = {"id": "p1", "manhole_id": 1, "ai_tags": {"snow": True}}
        block = self._html({"success": True, "features": {
            "plush": {"photos": []},
            "snow": {"photos": [photo, {**photo, "id": "p2"}]},
        }})
        self.assertIn('href="gallery/snow/"', block)
        self.assertNotIn('href="gallery/plush/"', block)  # 写真の無い特集は出さない
        self.assertIn("写真2枚", block)
        self.assertIn('src="https://pokefuta.com/api/photo/p1?size=small"', block)
        self.assertIn('loading="lazy"', block)
        self.assertNotIn('loading="eager"', block)
        self.assertIn('href="gallery/"', block)

    def test_only_plush_and_snow_on_top(self) -> None:
        photo = {"id": "p1", "manhole_id": 1, "ai_tags": {}}
        features = {key: {"photos": [photo]} for key in module.GALLERY_FEATURES}
        block = self._html({"success": True, "features": features})
        links = re.findall(r'href="gallery/(\w+)/"', block)
        self.assertEqual(["plush", "snow"], links)

    def test_no_data_hides_the_section(self) -> None:
        self.assertEqual(self._html(None).strip(), "")
        self.assertEqual(self._html({"success": False}).strip(), "")


class CommittedIndexTest(unittest.TestCase):
    """コミット済みの apps/web/index.html（本番は dist 側で生成し直す）。"""

    def setUp(self) -> None:
        self.html = INDEX.read_text(encoding="utf-8")

    def test_every_marker_is_present(self) -> None:
        for name in ["head", *module.RENDERERS]:
            with self.subTest(name=name):
                self.assertIn(f"<!-- home:{name}:start -->", self.html)
                self.assertIn(f"<!-- home:{name}:end -->", self.html)

    def test_leaflet_is_not_in_the_static_html(self) -> None:
        """Leaflet 本体と地図タイルは HTML に直接書かない（top-home-map.js が幅を見て読み込む）。"""
        self.assertNotRegex(self.html, r'<script[^>]+leaflet')
        self.assertNotRegex(self.html, r'<link[^>]+leaflet')
        self.assertNotIn("tile.openstreetmap.org", self.html)
        self.assertIn('<script src="./assets/top-home-map.js?v=', self.html)

    def test_hero_text_and_links_are_static_at_every_width(self) -> None:
        """H1・件数・主要リンクはデスクトップでも静的HTMLにある（地図の中には入れない）。"""
        hero = _block(self.html, "hero")
        self.assertRegex(hero, r'<h1 class="home-h1" id="home-h1">全国[\d,]+枚のポケふたを、<wbr>地図と一覧から探す</h1>')
        self.assertEqual(4, hero.count('<div class="home-stat">'))
        for href in ('href="map.html"', 'href="#home-pref"', 'href="pokemon/"'):
            self.assertIn(href, hero)
        for section in ("home-photos", "home-pref", "home-purpose", "home-events"):
            self.assertIn(f'id="{section}"', self.html)

    def test_sections_follow_click_order(self) -> None:
        """GA4 でクリックした人の多い順に並べる（2026-12 の見直し）。探し方を選ぶは他の節と重なるので置かない。"""
        markers = ["<!-- home:hero:start -->", "<!-- home:pref:start -->", 'id="home-purpose"',
                   "<!-- home:gallery:start -->", "<!-- adsense:home -->", "<!-- home:newrelease:start -->",
                   "<!-- home:events:start -->", "<!-- home:photos:start -->"]
        positions = [self.html.index(m) for m in markers]
        self.assertEqual(sorted(positions), positions)
        self.assertNotIn("<!-- home:ways:start -->", self.html)

    def test_single_h1_and_description(self) -> None:
        self.assertEqual(1, self.html.count("<h1"))
        self.assertEqual(1, self.html.count('<meta name="description"'))
        self.assertIn("top-home.css?v=", self.html)


    def test_regenerating_with_repo_data_keeps_counts_consistent(self) -> None:
        dataset = ROOT / "docs" / "pokefuta.ndjson"
        if not dataset.exists():
            self.skipTest("dataset not available")
        data = module.load_data(today=TODAY)
        html = module.apply_blocks(self.html, data)
        installed = len(data.installed_prefectures)
        self.assertIn(f"全国{installed}都道府県・{data.total}枚", _block(html, "head"))
        self.assertEqual(installed, len(re.findall(r'class="home-pref__name"', html)))
        self.assertEqual(47 - installed, len(re.findall(r'<a href="prefectures/[a-z]+/">', _block(html, "pref"))))


class MapScriptTest(unittest.TestCase):
    """top-home-map.js：スマホ幅では Leaflet もタイルも読み込まない。"""

    def setUp(self) -> None:
        source = (ROOT / "apps/web/assets/top-home-map.js").read_text(encoding="utf-8")
        # 先頭の説明コメントは検査対象から外す（「ndjson / top-feed を取りに行かない」と書いてあるため）
        self.js = re.sub(r"/\*.*?\*/", "", source, count=1, flags=re.DOTALL)

    def test_leaflet_loads_only_after_the_desktop_media_query_matches(self) -> None:
        self.assertIn("window.matchMedia('(min-width: 960px)')", self.js)
        on_change = self.js[self.js.index("function onChange()"):]
        self.assertLess(on_change.index("if (!desktop.matches) return;"), on_change.index("loadLeaflet(init)"))
        # タイルは init（= Leaflet 読み込み後）の中でだけ追加する
        self.assertEqual(1, self.js.count("tile.openstreetmap.org"))
        self.assertLess(self.js.index("function init()"), self.js.index("tile.openstreetmap.org"))

    def test_no_double_init_or_duplicate_listeners(self) -> None:
        self.assertIn("if (state === 'idle')", self.js)
        self.assertEqual(1, self.js.count("addEventListener('change', onChange)"))
        self.assertEqual(1, self.js.count("L.map("))

    def test_uses_embedded_pins_not_runtime_datasets(self) -> None:
        self.assertIn("home-map-data", self.js)
        self.assertNotIn("pokefuta.ndjson", self.js)
        self.assertNotIn("top-feed", self.js)
        self.assertNotIn("fetch(", self.js)

    def test_pins_lead_to_the_full_screen_map_and_are_tracked(self) -> None:
        self.assertIn("'map.html?pref=' + encodeURIComponent(pin.prefecture)", self.js)
        self.assertIn("trackEvent('click_map_pin', { surface: 'top_map_hero'", self.js)
        self.assertNotRegex(self.js, r"\bsource:")

    def test_leaflet_is_pinned_with_subresource_integrity(self) -> None:
        self.assertIn("leaflet@1.9.4", self.js)
        self.assertEqual(2, self.js.count("sha256-"))


if __name__ == "__main__":
    unittest.main()
