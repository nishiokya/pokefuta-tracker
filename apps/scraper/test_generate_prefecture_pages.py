from __future__ import annotations

import copy
import importlib.util
import json
import re
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

MODULE_PATH = Path(__file__).with_name("generate_prefecture_pages.py")
SPEC = importlib.util.spec_from_file_location("generate_prefecture_pages", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)

from apps.scraper.prefecture_completion import PREFECTURES_WITHOUT_POKEFUTA  # noqa: E402


def _visit_guide_html(html: str) -> str:
    """回り方の案内（地図の後ろ）の section だけを切り出す。"""
    # 所要時間・旅の記録の節も class="visit-guide" なので、見出しの id で回り方の案内を選ぶ
    start = html.index('<section class="visit-guide" aria-labelledby="visit-guide-heading"')
    return html[start:html.index("</section>", start)]


class GeneratePrefecturePagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.records = MODULE.load_records(MODULE.DEFAULT_MANHOLES)
        cls.pokemon_slugs = MODULE.load_pokemon_slugs(MODULE.DEFAULT_POKEMON)
        cls.photos = MODULE.load_photos(MODULE.DEFAULT_PHOTOS)
        cls.trivia = MODULE.load_trivia(MODULE.DEFAULT_TRIVIA)

    def test_app_links_carry_the_source_prefecture(self) -> None:
        """写真館側でどの県から来たかを GA4 で追えるようにする。

        `from=data` だけだと図鑑由来であることしか分からず、
        /prefectures/ の施策（イベント掲載・内容充実）を県単位で評価できない。
        """
        self.assertEqual(MODULE.campaign_params("kagawa"), "from=data&pref=kagawa")
        self.assertIn("&pref=kagawa", MODULE.upload_url("9002", "kagawa"))
        self.assertIn("?from=data&pref=kagawa", MODULE._visits_url("kagawa"))
        self.assertIn("?from=data&pref=kagawa", MODULE._nearby_url("kagawa"))

    def test_app_links_omit_the_prefecture_when_slug_is_missing(self) -> None:
        """slug が無いときに pref= を空で送ると、GA4 側で空値の行が増えるだけなので付けない。"""
        self.assertEqual(MODULE.campaign_params(""), "from=data")
        self.assertEqual(MODULE._visits_url(""), "https://pokefuta.com/visits?from=data")

    def test_generates_all_47_prefectures_including_empty(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            count = MODULE.generate_all(
                self.records, self.pokemon_slugs, self.trivia, output,
                photos=self.photos,
            )
            self.assertEqual(47, count)
            self.assertEqual(47, len(list(output.glob("*/index.html"))))
            yamanashi = (output / "yamanashi" / "index.html").read_text(encoding="utf-8")
            self.assertIn("現在未設置", yamanashi)
            self.assertIn("canonical", yamanashi)

    def _akita(self) -> str:
        coverage = MODULE.prefecture_coverage(self.records)
        records = [r for r in self.records if r.get("prefecture") == "秋田県"]
        return MODULE.build_page(
            "秋田県", "akita", records, MODULE.build_rankings(self.records)["秋田県"],
            self.pokemon_slugs, self.trivia.get("秋田県"), photos=self.photos,
            coverage=coverage["秋田県"], complete=MODULE.complete_prefectures(coverage),
        )

    def test_coverage_is_one_sentence_in_the_municipality_guide(self) -> None:
        """「ポケふたがある市町村（5/25）」の段は、すぐ上の「市町村別の設置枚数」とヒーローの「設置市町村」と
        同じことを言っていたので、全国順位だけ市町村別の欄の説明に1文で入れる。"""
        html = self._akita()
        self.assertNotIn('aria-labelledby="coverage-heading"', html)
        guide = html[html.index('aria-labelledby="municipality-heading"'):]
        guide = guide[:guide.index("</section>")]
        self.assertIn("市町村のうち", guide)
        self.assertIn("ポケふたがある市町村の数は全国", guide)

    def test_pc_hero_shows_two_photos_and_lazy_loads_the_rest(self) -> None:
        html = self._akita()
        photos = html[html.index('<div class="hero-photos"'):]
        photos = photos[:photos.index("</div>")]
        imgs = photos.split("<img ")[1:]
        self.assertGreaterEqual(len(imgs), 3)
        self.assertTrue(all('loading="lazy"' not in img for img in imgs[:2]))
        self.assertTrue(all('loading="lazy"' in img for img in imgs[2:]))
        self.assertIn(".prefecture-hero .hero-photos > a:nth-child(n+3) { display: none; }", html)

    def test_pokemon_parks_section_lists_the_prefectures_parks(self) -> None:
        parks = MODULE.pokemon_parks.load_parks()
        fukushima = [p for p in parks if p["pref_name"] == "福島県"]
        self.assertEqual(4, len(fukushima))
        records = [r for r in self.records if r.get("prefecture") == "福島県"]
        html = MODULE.build_page(
            "福島県", "fukushima", records, MODULE.build_rankings(self.records)["福島県"],
            self.pokemon_slugs, self.trivia.get("福島県"), photos=self.photos,
            parks=fukushima, park_total=len(parks),
        )
        section = html[html.index('aria-labelledby="park-heading"'):]
        section = section[:section.index("</section>")]
        self.assertIn("福島県のポケモン公園", section)
        self.assertIn("ポケモンの遊具がある公園が4か所", section)
        for park in fukushima:
            self.assertIn(park["name"], section)
            self.assertIn(f'href="/manholes/{park["manhole_id"]}/"', section)
            self.assertIn(park["official_url"], section)
        # 古い順（浪江 2021-12 が先頭）
        self.assertLess(section.index("なみえまち"), section.index("こおりやまし"))
        self.assertIn("google.com/maps/search/?api=1&amp;query=", section)
        self.assertIn(f"全国のポケモン公園とポケふた（{len(parks)}か所）", section)
        self.assertIn('href="/features/pokemon-parks/"', section)
        # トリビアより前（開催中のイベントのすぐ後ろ）
        self.assertLess(html.index('aria-labelledby="park-heading"'), html.index('id="trivia-heading"'))

    def test_no_parks_section_without_parks(self) -> None:
        records = [r for r in self.records if r.get("prefecture") == "秋田県"]
        html = MODULE.build_page(
            "秋田県", "akita", records, MODULE.build_rankings(self.records)["秋田県"],
            self.pokemon_slugs, self.trivia.get("秋田県"), photos=self.photos, parks=[],
        )
        self.assertNotIn("park-heading", html)

    def test_fukui_page_has_required_sections_and_links(self) -> None:
        records = [r for r in self.records if r.get("prefecture") == "福井県"]
        html = MODULE.build_page(
            "福井県",
            "fukui",
            records,
            MODULE.build_rankings(self.records)["福井県"],
            self.pokemon_slugs,
            self.trivia["福井県"],
            photos=self.photos,
        )
        self.assertIn("福井県のポケふた全17枚", html)
        self.assertIn("福井県の設置マップ", html)
        self.assertIn("福井県で会えるポケモン", html)
        self.assertIn("福井県のマンホール一覧", html)
        self.assertIn("福井県のポケふたトリビア", html)
        self.assertIn("/pokemon/dragonite/", html)
        self.assertIn("/manholes/", html)
        self.assertIn("prefecture_manhole_click", html)
        self.assertIn(
            "訪れた人が撮った現地写真つきで1つの地図にまとめました。",
            html,
        )
        self.assertLess(html.index('id="map-heading"'), html.index('id="trivia-heading"'))
        self.assertIn("まず知りたい", html)
        self.assertIn(
            "福井県には17枚のポケふたがあります。県内16自治体に広がっています。",
            html,
        )
        self.assertIn("https://pokefuta.com/visits?from=data", html)
        self.assertNotIn("utm_", html)
        self.assertIn("prefecture_visit_cta_click", html)
        # ヒーローのボタンは「地図で探す」だけ。訪問記録は下の「記録して、次のポケふたへ」に残す
        hero = html[html.index('<header class="hero prefecture-hero">'):html.index("</header>")]
        self.assertIn("地図で探す", hero)
        self.assertNotIn("prefecture_visit_cta_click", hero)
        self.assertNotIn("prefecture_official_click", hero)
        # ボタン1つでもスマホで幅いっぱいにする
        self.assertIn(".hero-actions > .button:only-child { grid-column: 1 / -1; }", html)
        # ヒーローの「投稿するポケふたを選ぶ」は同ページ内スクロールだけなので置かない
        self.assertNotIn("投稿するポケふたを選ぶ", html)
        self.assertIn("prefecture_photo_upload_start", html)
        self.assertIn("prefecture_map_pin_click", html)
        self.assertIn("prefecture_google_maps_click", html)
        self.assertIn("prefecture_scroll_depth", html)
        self.assertIn("<!-- adsense:prefecture -->", html)
        self.assertIn("'page_path': '/prefectures/' + \"fukui\" + '/'", html)
        self.assertIn("site_type: 'map'", html)
        self.assertLess(
            html.index('id="manhole-heading"'),
            html.index('id="pokemon-heading"'),
        )
        self.assertIn("ほか13種類のポケモンを見る", html)
        self.assertEqual(25, html.count('class="pokemon-card"'))
        first_pokemon_section = html[
            html.index('<div class="pokemon-grid">'):
            html.index('<details class="pokemon-more">')
        ]
        self.assertEqual(12, first_pokemon_section.count('class="pokemon-card"'))

    def test_priority_prefectures_have_search_specific_metadata_and_place_guide(self) -> None:
        cases = {
            "北海道": {
                "slug": "hokkaido",
                "title": "北海道のポケふた最新50枚｜設置場所一覧・マップ",
                "h1": "北海道のポケふた最新50枚",
                "place": "札幌市",
            },
            "京都府": {
                "slug": "kyoto",
                "title": "京都のポケふた8枚はどこ？京都市・宇治市の場所一覧・地図",
                "h1": "京都（京都府）のポケふた8枚",
                "place": "宇治市",
            },
            "大阪府": {
                "slug": "osaka",
                "title": "大阪のポケふた5枚はどこ？東大阪市の場所一覧・地図",
                "h1": "大阪（大阪府）のポケふた5枚",
                "place": "東大阪市",
            },
        }
        rankings = MODULE.build_rankings(self.records)
        for prefecture, expected in cases.items():
            with self.subTest(prefecture=prefecture):
                records = [
                    record for record in self.records
                    if record.get("prefecture") == prefecture
                ]
                html = MODULE.build_page(
                    prefecture,
                    expected["slug"],
                    records,
                    rankings[prefecture],
                    self.pokemon_slugs,
                    self.trivia[prefecture],
                    photos=self.photos,
                )
                self.assertIn(f'<title>{expected["title"]}｜ポケふた図鑑</title>', html)
                self.assertIn(f'<h1>{expected["h1"]}</h1>', html)
                self.assertIn("市町村別の設置枚数", html)
                self.assertIn(f'<strong>{expected["place"]}</strong>', html)
                # 地図をヒーローのすぐ下に置き、市町村の案内はその後ろ
                self.assertLess(
                    html.index('id="map-heading"'),
                    html.index('id="municipality-heading"'),
                )

    def test_active_event_renders_section_with_link(self) -> None:
        events = MODULE.load_events(MODULE.DEFAULT_EVENTS)
        self.assertIn("高知県", events)
        kochi_event = events["高知県"][0]
        html = MODULE.build_page(
            "高知県",
            "kochi",
            [r for r in self.records if r.get("prefecture") == "高知県"],
            MODULE.build_rankings(self.records)["高知県"],
            self.pokemon_slugs,
            self.trivia.get("高知県"),
            events["高知県"],
        )
        self.assertIn("開催中のイベント・スタンプラリー", html)
        self.assertIn(kochi_event["url"], html)
        self.assertIn("prefecture_event_click", html)

    def test_chiba_guide_is_generated_with_resolving_anchors_and_sources(self) -> None:
        guides = MODULE.load_visit_guides(MODULE.DEFAULT_GUIDES)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            MODULE.generate_all(
                self.records, self.pokemon_slugs, self.trivia, output,
                photos=self.photos, visit_guides=guides,
            )
            html = (output / "chiba" / "index.html").read_text(encoding="utf-8")
            self.assertIn(
                "<title>千葉のポケふた4枚はどこ？香取市・佐原の場所一覧と地図｜ポケふた図鑑</title>", html
            )
            self.assertIn('<h1>千葉（千葉県）のポケふた4枚</h1>', html)
            self.assertLess(html.index('id="map-heading"'), html.index('id="visit-guide-heading"'))
            guide_html = _visit_guide_html(html)
            for mid in ("222", "223", "224", "225"):
                self.assertIn(f'href="#manhole-{mid}"', guide_html)
                self.assertEqual(1, html.count(f'id="manhole-{mid}"'))
                self.assertIn(f'href="/manholes/{mid}/"', html)
            for place in ("佐原駅前", "伊能忠敬記念館", "水郷佐原あやめパーク", "道の駅水の郷さわら"):
                self.assertIn(place, guide_html)
            self.assertIn("徒歩15分", guide_html)
            self.assertIn("4地点すべてを駅前の徒歩コースとして予定せず", guide_html)
            for source in guides["千葉県"]["sources"]:
                self.assertIn(source["url"], guide_html)
            self.assertIn('data-surface="visit_guide"', guide_html)
            self.assertNotIn("utm_", html)
            self.assertIn('href="https://data.pokefuta.com/prefectures/chiba/"', html)
            hyogo = (output / "hyogo" / "index.html").read_text(encoding="utf-8")
            self.assertNotIn('id="visit-guide-heading"', hyogo)
            self.assertIn('id="municipality-heading"', hyogo)

    def test_fukushima_guide_groups_all_installed_stops_by_region(self) -> None:
        guides = MODULE.load_visit_guides(MODULE.DEFAULT_GUIDES)
        records = [r for r in self.records if r.get("prefecture") == "福島県"]
        html = MODULE.build_page(
            "福島県", "fukushima", records,
            MODULE.build_rankings(self.records)["福島県"],
            self.pokemon_slugs, self.trivia["福島県"],
            photos=self.photos, visit_guide=guides["福島県"],
        )
        guide_html = _visit_guide_html(html)
        self.assertIn("福島のポケふたの回り方", guide_html)
        for heading, count in (("会津から回る", 11), ("中通りから回る", 21), ("浜通りから回る", 11)):
            self.assertIn(f"{heading}（{count}地点）", guide_html)
        installed_ids = {
            str(r["id"]) for r in records
            if r.get("installed") is not False and r.get("status", "active") == "active"
        }
        self.assertEqual(43, len(installed_ids))
        for mid in installed_ids:
            self.assertEqual(1, guide_html.count(f'href="#manhole-{mid}"'))
            self.assertEqual(1, html.count(f'id="manhole-{mid}"'))
        # 小野町 #461 は公式が「設置予定」のままだが、現地写真で設置を確かめている
        self.assertIn("461", installed_ids)
        self.assertIn("全地点を1日で巡る前提にせず", guide_html)
        for source in guides["福島県"]["sources"]:
            self.assertIn(source["url"], guide_html)
        self.assertIn('data-surface="visit_guide"', guide_html)
        self.assertNotIn("utm_", html)

        installed_records = [
            {**r, "installed": True} if str(r["id"]) == "461" else r
            for r in records
        ]
        installed_html = MODULE._visit_guide_html(installed_records, guides["福島県"])
        self.assertIn("中通りから回る（21地点）", installed_html)
        self.assertIn('href="#manhole-461"', installed_html)

    def test_yamagata_and_nagasaki_guides_cover_every_stop_by_region(self) -> None:
        guides = MODULE.load_visit_guides(MODULE.DEFAULT_GUIDES)
        cases = (
            ("山形県", "yamagata", "山形のポケふた5枚｜山形市・寒河江・鶴岡などの場所一覧・地図",
             (("村山：山形駅前・寒河江", 2), ("最上：大蔵村", 1), ("置賜：小国町", 1),
              ("庄内：鶴岡市", 1))),
            ("長崎県", "nagasaki", "長崎のポケふた15枚｜デンリュウの設置場所一覧・地図",
             (("長崎市周辺：長崎・時津・西海", 3), ("県央：大村・諫早・東彼杵・波佐見", 4),
              ("島原半島：島原・雲仙", 2), ("県北：佐世保・佐々", 2),
              ("離島：壱岐・対馬・五島・新上五島", 4))),
        )
        for prefecture, slug, title, routes in cases:
            with self.subTest(prefecture=prefecture):
                records = [r for r in self.records if r.get("prefecture") == prefecture]
                html = MODULE.build_page(
                    prefecture, slug, records,
                    MODULE.build_rankings(self.records)[prefecture],
                    self.pokemon_slugs, self.trivia[prefecture],
                    photos=self.photos, visit_guide=guides[prefecture],
                )
                self.assertIn(f"<title>{title}｜ポケふた図鑑</title>", html)
                guide_html = _visit_guide_html(html)
                for heading, count in routes:
                    self.assertIn(f"{heading}（{count}地点）", guide_html)
                for record in records:
                    mid = str(record["id"])
                    self.assertEqual(1, guide_html.count(f'href="#manhole-{mid}"'))
                    self.assertEqual(1, html.count(f'id="manhole-{mid}"'))
                self.assertNotIn(f">{prefecture}/", guide_html)
                for source in guides[prefecture]["sources"]:
                    self.assertIn(source["url"], guide_html)
                self.assertNotIn("utm_", html)

    def test_kyoto_and_osaka_guides_cover_every_installed_lid_with_official_access(self) -> None:
        """京都・大阪は9月の改善後も9〜10位のまま。公式マップの駅・バス停からの行き方で回り方を足した。"""
        guides = MODULE.load_visit_guides(MODULE.DEFAULT_GUIDES)
        cases = {
            "京都府": (("159", "160", "161", "162", "163", "352", "353", "382"),
                       ("市バス「嵐山公園」から徒歩約2分", "JR梅小路京都西駅から徒歩約1分", "朝霧橋の東側", "ニンテンドーミュージアムの施設内")),
            "大阪府": (("206", "209", "210", "207", "208"),
                       ("西へまっすぐ徒歩6分", "スクラムロード花園", "サンロード瓢箪山商店街", "石切参道商店街")),
        }
        for prefecture, (ids, facts) in cases.items():
            with self.subTest(prefecture=prefecture):
                records = [r for r in self.records if r.get("prefecture") == prefecture]
                html = MODULE._visit_guide_html(records, guides[prefecture])
                self.assertNotEqual("", html)
                for mid in ids:
                    self.assertIn(f'href="#manhole-{mid}"', html)
                for fact in facts:
                    self.assertIn(fact, html)
                for source in guides[prefecture]["sources"]:
                    self.assertIn(source["url"], html)
        # 大阪は「市役所から東へ進む順」と書いているので、地点の並びが経度の順になっていること
        # （花園中央公園の2枚は、ライコウ #209 が西・トゲデマルとワンパチ #210 が東）
        osaka_records = [r for r in self.records if r.get("prefecture") == "大阪府"]
        osaka = MODULE._visit_guide_html(osaka_records, guides["大阪府"])
        west_to_east = [str(r["id"]) for r in sorted(osaka_records, key=lambda r: float(r["lng"]))]
        self.assertEqual(west_to_east, guides["大阪府"]["manhole_ids"])
        order = [osaka.index(f'href="#manhole-{mid}"') for mid in west_to_east]
        self.assertEqual(order, sorted(order))

    def test_complete_visit_guide_is_hidden_for_duplicate_or_omitted_stop(self) -> None:
        guide = MODULE.load_visit_guides(MODULE.DEFAULT_GUIDES)["福島県"]
        records = [r for r in self.records if r.get("prefecture") == "福島県"]
        for mutation in ("duplicate", "omitted"):
            with self.subTest(mutation=mutation):
                changed = copy.deepcopy(guide)
                if mutation == "duplicate":
                    changed["routes"][1]["manhole_ids"].append("248")
                else:
                    changed["routes"][1]["manhole_ids"].remove("460")
                self.assertEqual("", MODULE._visit_guide_html(records, changed))

    def test_visit_guide_is_hidden_if_any_stop_is_missing_or_not_installed(self) -> None:
        guide = MODULE.load_visit_guides(MODULE.DEFAULT_GUIDES)["千葉県"]
        records = [r for r in self.records if r.get("prefecture") == "千葉県"]
        for changes in ({"installed": False}, {"status": "inactive"}):
            with self.subTest(changes=changes):
                changed = [{**r, **changes} if r["id"] == "224" else r for r in records]
                self.assertEqual("", MODULE._visit_guide_html(changed, guide))
        self.assertEqual("", MODULE._visit_guide_html([r for r in records if r["id"] != "224"], guide))
        self.assertEqual("", MODULE._visit_guide_html([], guide))

    def test_visit_guide_escapes_editorial_content_and_rejects_non_https_sources(self) -> None:
        guide = {
            "heading": '<script>alert("x")</script>', "intro": "A & B",
            "manhole_ids": ["sample"], "sections": [], "checked_on": "2026-10-04",
            "sources": [{"url": "javascript:alert(1)", "label": "unsafe"}],
        }
        html = MODULE._visit_guide_html([{"id": "sample", "address": "<unsafe>"}], guide)
        self.assertNotIn("<script>", html)
        self.assertNotIn("javascript:", html)
        self.assertIn("A &amp; B", html)
        self.assertIn("&lt;unsafe&gt;", html)

    def test_visit_guide_address_drops_prefecture_and_is_kept_out_of_snippets(self) -> None:
        guide = {
            "heading": "h", "intro": "i", "manhole_ids": ["354"], "sections": [],
            "checked_on": "2026-10-20", "sources": [],
        }
        record = {
            "id": "354", "prefecture": "長崎県", "city": "長崎",
            "address": "長崎県長崎市尾上町5-6",
        }
        html = MODULE._visit_guide_html([record], guide)
        self.assertIn("<span data-nosnippet>長崎市尾上町5-6</span>", html)
        self.assertNotIn("長崎県長崎市", html)

    def test_headline_event_is_used_until_headline_until(self) -> None:
        """新しいポケふたの発表は、告知の期間とは別に headline_until まで検索結果向けの文に出す。"""
        event = {
            "title": "新しいポケふた",
            "url": "https://example.com/",
            "start": date(2026, 10, 22),
            "end": date(2026, 10, 31),
            "headline": "新しいポケふた5枚が発表されました。",
            "headline_until": "2026-11-30",
        }
        plain = {**event, "headline": ""}
        self.assertIsNone(MODULE._headline_event([event], date(2026, 10, 21)))
        self.assertIs(MODULE._headline_event([plain, event], date(2026, 11, 15)), event)
        self.assertIsNone(MODULE._headline_event([event], date(2026, 12, 1)))
        no_until = {k: v for k, v in event.items() if k != "headline_until"}
        self.assertIsNone(MODULE._headline_event([no_until], date(2026, 11, 1)))

    def test_headline_event_leads_title_description_and_intro(self) -> None:
        records = [r for r in self.records if r.get("prefecture") == "高知県"]
        event = {
            "title": "新しいポケふた",
            "url": "https://example.com/",
            "start": date(2020, 1, 1),
            "end": date(2020, 1, 2),
            "headline": "新しいポケふた5枚が発表されました。",
            "headline_title": "高知県のポケふた{count}枚｜10月に新しく5枚",
            "headline_until": "2999-12-31",
        }
        html = MODULE.build_page(
            "高知県", "kochi", records,
            MODULE.build_rankings(self.records)["高知県"],
            self.pokemon_slugs, self.trivia.get("高知県"), [event],
        )
        self.assertIn(f"<title>高知県のポケふた{len(records)}枚｜10月に新しく5枚｜ポケふた図鑑</title>", html)
        self.assertIn('<meta name="description" content="新しいポケふた5枚が発表されました。高知県', html)
        self.assertIn("<p>新しいポケふた5枚が発表されました。高知県には", html)
        # 告知の期間（end）は過ぎているので、イベント欄には出さない
        self.assertNotIn("https://example.com/", html)

    def test_headline_fills_counts_from_data(self) -> None:
        """見出しは数か月出るので、枚数は {count}/{installed_count}/{planned_count} でデータから入れる。"""
        records = [dict(r) for r in self.records if r.get("prefecture") == "高知県"]
        records[0] = {**records[0], "installed": False}
        records[1] = {**records[1], "installed": False}
        event = {
            "title": "新しいポケふた", "url": "https://example.com/",
            "start": date(2020, 1, 1), "end": date(2020, 1, 2),
            "headline": "新作が加わり全{count}枚になりました（{installed_count}枚設置済み・{planned_count}枚は設置予定）。",
            "headline_title": "高知県のポケふた{count}枚｜新作を含む地図",
            "headline_until": "2999-12-31",
        }
        html = MODULE.build_page(
            "高知県", "kochi", records,
            MODULE.build_rankings(self.records)["高知県"],
            self.pokemon_slugs, self.trivia.get("高知県"), [event],
        )
        n = len(records)
        self.assertIn(f"<title>高知県のポケふた{n}枚｜新作を含む地図｜ポケふた図鑑</title>", html)
        self.assertIn(f"新作が加わり全{n}枚になりました（{n - 2}枚設置済み・2枚は設置予定）。", html)

    def test_intro_tells_planned_lids_apart(self) -> None:
        """設置前の蓋（installed: false）が count に入る県は、「N枚あります」の後に設置予定の枚数と市町村を添える。"""
        records = [dict(r) for r in self.records if r.get("prefecture") == "高知県"]
        records[0] = {**records[0], "installed": False}
        place = MODULE._municipality_counts(records[:1])[0][0]
        intro = MODULE._hero_intro("高知県", len(records), self.trivia.get("高知県"), records=records)
        self.assertIn(f"高知県には{len(records)}枚のポケふたがあります。", intro)
        self.assertIn(f"うち1枚（{place}）は設置予定で、設置されしだい写真を募集します。", intro)
        installed = [r for r in self.records if r.get("prefecture") == "高知県"]
        plain = MODULE._hero_intro("高知県", len(installed), self.trivia.get("高知県"), records=installed)
        self.assertNotIn("設置予定", plain)

    def test_expired_event_is_hidden(self) -> None:
        import datetime

        past = datetime.date(2020, 1, 1)
        html = MODULE._events_html(
            [
                {
                    "title": "終了イベント",
                    "url": "https://example.com/",
                    "start": past,
                    "end": past,
                }
            ]
        )
        self.assertEqual("", html)

    def test_prefecture_without_events_has_no_event_section(self) -> None:
        html = MODULE.build_page(
            "福井県",
            "fukui",
            [r for r in self.records if r.get("prefecture") == "福井県"],
            MODULE.build_rankings(self.records)["福井県"],
            self.pokemon_slugs,
            self.trivia["福井県"],
        )
        self.assertNotIn("開催中のイベント・スタンプラリー", html)

    def test_breadcrumb_goes_to_prefecture_index(self) -> None:
        html = MODULE.build_page(
            "福井県",
            "fukui",
            [r for r in self.records if r.get("prefecture") == "福井県"],
            MODULE.build_rankings(self.records)["福井県"],
            self.pokemon_slugs,
            self.trivia["福井県"],
        )
        nav = html.split('<nav class="breadcrumb"', 1)[1].split("</nav>", 1)[0]
        self.assertIn('<a href="/prefectures/">都道府県一覧</a>', nav)
        self.assertNotIn("/summary/", nav)
        ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html).group(1))
        crumb = ld["breadcrumb"]["itemListElement"][1]
        self.assertEqual(crumb["name"], "都道府県一覧")
        self.assertEqual(crumb["item"], "https://data.pokefuta.com/prefectures/")

    def test_empty_prefecture_meta_description_is_complete(self) -> None:
        html = MODULE.build_page(
            "群馬県",
            "gunma",
            [],
            None,
            self.pokemon_slugs,
            self.trivia["群馬県"],
        )
        self.assertIn(
            "現在の設置枚数や全国のポケモンマンホール情報を確認できます。",
            html,
        )
        self.assertIn(
            "群馬県では、現在ポケふたの設置を確認できていません。",
            html,
        )
        hero = html[html.index('<header class="hero prefecture-hero">'):html.index("</header>")]
        self.assertIn('href="/summary/"', hero)
        self.assertNotIn('href="#manhole-list"', hero)
        self.assertNotIn('href="#prefecture-map"', hero)
        self.assertIn("全国のポケふたから次の行き先を探す", html)
        self.assertNotIn("STEP 1", html)

    def test_prefecture_without_any_pokefuta_omits_the_empty_sections(self) -> None:
        """ポケふたが1枚も無い県で、空セクションを並べない。

        以前は8セクション中7つが「未設置」の言い換えで、実測の engagementRate は
        0.28〜0.41（/prefectures 全体は 0.753）、滞在13〜45秒だった。
        中身の無い見出しを出さず、実際に行ける先だけを見せる。
        """
        html = MODULE.build_page(
            "群馬県", "gunma", [], None, self.pokemon_slugs, self.trivia["群馬県"],
        )
        for heading_id in (
            'id="map-heading"',        # ピンが0本の地図
            'id="photo-heading"',      # 写真0枚
            'id="manhole-heading"',    # 一覧0件
            'id="pokemon-heading"',    # ポケモン0種
            'id="trivia-heading"',     # 中身は未設置文のみ
        ):
            self.assertNotIn(heading_id, html)

        # 代わりに、行ける先が本文の先頭に来る
        self.assertIn('id="related-heading"', html)
        self.assertLess(html.index('id="related-heading"'), html.index('id="journey-heading"'))

        # 地図の div を出さないので、JS が null 参照で落ちないこと
        self.assertNotIn('id="prefecture-map"', html)
        self.assertIn("if (!mapElement) {", html)

        # inject_adsense.py が要求するマーカーは空の県にも必要
        self.assertIn("<!-- adsense:prefecture -->", html)

    def test_empty_prefecture_lists_nearest_installed_pokefuta(self) -> None:
        """0枚の県の検索流入に、県外で近いポケふたを直線距離つきで返す。"""
        # 未設置県が増減したら起点の県庁も揃える（設置された県は自動で通常ページへ戻る）
        self.assertEqual(
            set(MODULE.EMPTY_PREFECTURE_ORIGINS), set(PREFECTURES_WITHOUT_POKEFUTA)
        )
        for prefecture, slug in MODULE.PREFECTURES:
            if prefecture not in MODULE.EMPTY_PREFECTURE_ORIGINS:
                continue
            with self.subTest(prefecture=prefecture):
                nearest = MODULE._nearest_pokefuta(prefecture, self.records)
                self.assertEqual(len(nearest), MODULE.NEAREST_POKEFUTA_LIMIT)
                distances = [distance for distance, _ in nearest]
                self.assertEqual(distances, sorted(distances))
                for _, record in nearest:
                    self.assertNotEqual(record["prefecture"], prefecture)
                    self.assertIsNot(record.get("installed"), False)

                html = MODULE.build_page(
                    prefecture, slug, [], None, self.pokemon_slugs,
                    self.trivia.get(prefecture), all_records=self.records,
                )
                title = re.search(r"<title>(.*?)</title>", html).group(1)
                self.assertIn("県内は未設置", title)
                near = MODULE._short_prefecture_name(nearest[0][1]["prefecture"])
                self.assertIn(near, title)
                self.assertIn('id="nearest-heading"', html)
                self.assertEqual(
                    html.count('data-surface="nearest_pokefuta"'),
                    MODULE.NEAREST_POKEFUTA_LIMIT,
                )
                for _, record in nearest:
                    self.assertIn(f'href="/manholes/{record["id"]}/"', html)
                self.assertIn("直線", html)
                section = re.search(
                    r'<section class="visit-guide" aria-labelledby="nearest-heading">.*?</section>',
                    html, re.S,
                ).group(0)
                # 施設名の無い蓋は「香川県/三豊市」になる。住所に県名があるので重ねない。
                self.assertIsNone(re.search(r"[都道府県]/", section))
                description = re.search(r'name="description" content="([^"]*)"', html).group(1)
                if len(MODULE._nearest_prefectures(nearest)) > 3:
                    self.assertIn("など", title)
                    self.assertIn("など", description)
                self.assertLess(
                    html.index('id="nearest-heading"'), html.index('id="journey-heading"')
                )

    def test_empty_prefecture_keeps_the_old_title_without_records(self) -> None:
        """全件を渡さない呼び出しは従来どおり（距離を出せないので推測しない）。"""
        html = MODULE.build_page(
            "広島県", "hiroshima", [], None, self.pokemon_slugs, self.trivia.get("広島県"),
        )
        self.assertIn("<title>広島県のポケふた｜設置状況・ポケモンマンホール情報｜ポケふた図鑑</title>", html)
        self.assertNotIn('id="nearest-heading"', html)

    def test_low_ctr_prefectures_get_municipality_titles_from_data(self) -> None:
        by_pref: dict[str, list[dict]] = {}
        for record in self.records:
            by_pref.setdefault(record["prefecture"], []).append(record)
        self.assertFalse(MODULE.MUNICIPALITY_SEO_PREFECTURES & set(MODULE.PREFECTURE_SEO))
        for prefecture, slug in MODULE.PREFECTURES:
            if prefecture not in MODULE.MUNICIPALITY_SEO_PREFECTURES:
                continue
            records = by_pref[prefecture]
            with self.subTest(prefecture=prefecture):
                html = MODULE.build_page(
                    prefecture, slug, records, 1, self.pokemon_slugs,
                    self.trivia.get(prefecture), photos=self.photos,
                    all_records=self.records,
                )
                title = re.search(r"<title>(.*?)</title>", html).group(1)
                short = MODULE._short_prefecture_name(prefecture)
                self.assertTrue(title.startswith(f"{short}のポケふた{len(records)}枚はどこ？"))
                first_city = MODULE._municipality_counts(records)[0][0]
                self.assertIn(first_city, title)
                self.assertIn('id="municipality-heading"', html)
                self.assertNotIn('id="nearest-heading"', html)

        # ポケモン名が無いデータでも説明文が崩れない
        title, description, _ = MODULE._prefecture_seo(
            "富山県", 1, [{"prefecture": "富山県", "city": "富山市", "pokemons": []}]
        )
        self.assertNotIn("、を", description)
        self.assertNotIn("描かれたデザイン", description)
        self.assertTrue(description.endswith("富山市の設置場所と住所を確認できます。"))

        # 対象外の県は従来のタイトルのまま
        html = MODULE.build_page(
            "三重県", "mie", by_pref["三重県"], 1, self.pokemon_slugs,
            self.trivia.get("三重県"), all_records=self.records,
        )
        self.assertIn(f"<title>三重県のポケふた{len(by_pref['三重県'])}枚｜設置場所マップ・ポケモン一覧｜ポケふた図鑑</title>", html)
        self.assertNotIn('id="municipality-heading"', html)

    def test_photo_title_needs_every_photo_to_render(self) -> None:
        """写真データにあっても画像ファイルが無い蓋がある県は「現地写真つき」と名乗らない。"""
        records = [r for r in self.records if r.get("prefecture") == "福井県"]
        photos = {str(r["id"]): {"created_at": "2026-01-01T00:00:00Z"} for r in records}
        missing = str(records[0]["id"])
        def asset_url(record, photo):
            return "" if str(record.get("id")) == missing else "/manhole/image/x_latest.jpeg"
        with mock.patch.object(MODULE, "_photo_asset_url", side_effect=asset_url):
            html = MODULE.build_page(
                "福井県", "fukui", records, 1, self.pokemon_slugs, self.trivia["福井県"], photos=photos,
            )
        self.assertNotIn("現地写真つき", html)
        with mock.patch.object(MODULE, "_photo_asset_url", return_value="/manhole/image/x_latest.jpeg"):
            html = MODULE.build_page(
                "福井県", "fukui", records, 1, self.pokemon_slugs, self.trivia["福井県"], photos=photos,
            )
        self.assertIn("現地写真つき地図・一覧", html)

    def test_cover_photo_and_date_modified(self) -> None:
        """検索結果のサムネイルは県の現地写真（点数の高いもの）、dateModified は蓋の追加と写真の投稿の新しい方。"""
        records = [
            {"id": "1", "prefecture": "福井県", "added_at": "2025-10-26T00:00:00+09:00"},
            {"id": "2", "prefecture": "福井県", "added_at": "2025-10-26T00:00:00+09:00"},
        ]
        photos = {
            "1": {"created_at": "2026-10-20T16:00:00Z", "quality_score": 0.5},
            "2": {"created_at": "2026-09-01T00:00:00Z", "quality_score": 0.9},
        }
        with mock.patch.object(MODULE, "_photo_asset_url",
                               side_effect=lambda r, p: f"/manhole/image/{r['id']}_latest.jpeg"):
            entries = MODULE._photo_entries(records, photos)
            self.assertEqual(MODULE._cover_photo_url(entries), "https://data.pokefuta.com/manhole/image/2_latest.jpeg")
            # 2026-10-20T16:00Z は JST では 10-21
            self.assertEqual(MODULE._date_modified(records, entries), "2026-10-21")
        self.assertEqual(MODULE._cover_photo_url([]), "")
        self.assertEqual(MODULE._date_modified([{"added_at": "不明"}], []), "")

    def test_page_uses_cover_photo_for_og_image_and_json_ld(self) -> None:
        records = [r for r in self.records if r.get("prefecture") == "福井県"]
        photos = {str(r["id"]): {"created_at": "2026-01-01T00:00:00Z"} for r in records}
        with mock.patch.object(MODULE, "_photo_asset_url", return_value="/manhole/image/x_latest.jpeg"):
            html = MODULE.build_page(
                "福井県", "fukui", records, 1, self.pokemon_slugs, self.trivia["福井県"], photos=photos,
            )
        self.assertIn('<meta property="og:image" content="https://data.pokefuta.com/manhole/image/x_latest.jpeg">', html)
        self.assertIn('content="index,follow,max-image-preview:large"', html)
        ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))
        self.assertEqual(ld["primaryImageOfPage"]["url"], "https://data.pokefuta.com/manhole/image/x_latest.jpeg")
        self.assertEqual(ld["dateModified"], "2026-01-01")
        # 写真が無い県は共通の画像のままで、画像の構造化データも出さない
        html = MODULE.build_page("福井県", "fukui", records, 1, self.pokemon_slugs, self.trivia["福井県"])
        self.assertIn(MODULE.OG_IMAGE, html)
        self.assertNotIn("primaryImageOfPage", html)

    def test_cover_photo_skips_uninstalled_lids(self) -> None:
        """設置予定・撤去の蓋の写真は、点数が高くても県の代表写真にしない（写真欄に出ないため）。"""
        records = [r for r in self.records if r.get("prefecture") == "福井県"][:2]
        records = [{**records[0], "installed": False}, records[1]]
        photos = {
            str(records[0]["id"]): {"created_at": "2026-01-01T00:00:00Z", "quality_score": 0.99},
            str(records[1]["id"]): {"created_at": "2026-01-01T00:00:00Z", "quality_score": 0.1},
        }
        with mock.patch.object(MODULE, "_photo_asset_url",
                               side_effect=lambda r, p: f"/manhole/image/{r['id']}_latest.jpeg"):
            html = MODULE.build_page(
                "福井県", "fukui", records, 1, self.pokemon_slugs, self.trivia["福井県"], photos=photos,
            )
        self.assertIn(f'og:image" content="https://data.pokefuta.com/manhole/image/{records[1]["id"]}_latest.jpeg"', html)

    def test_visit_search_copy_matches_description_and_visible_intro(self) -> None:
        for prefecture, slug in (
            ("京都府", "kyoto"), ("埼玉県", "saitama"), ("神奈川県", "kanagawa"),
        ):
            with self.subTest(prefecture=prefecture):
                records = [r for r in self.records if r.get("prefecture") == prefecture]
                html = MODULE.build_page(
                    prefecture, slug, records, 1, self.pokemon_slugs,
                    self.trivia[prefecture], photos={},
                    coverage=MODULE.prefecture_coverage(self.records)[prefecture],
                )
                description = re.search(r'<meta name="description" content="([^"]+)"', html).group(1)
                self.assertNotIn("現地写真", description)
                self.assertIn(f'property="og:description" content="{description}"', html)
                self.assertIn(f'name="twitter:description" content="{description}"', html)
                if records and not any(r.get("installed") is False for r in records):
                    self.assertIn(f"{prefecture}のポケふた{len(records)}枚は、", description)
                    self.assertIn("地図", description)
                    self.assertIn("巡る計画を立てられます。", description)
                    self.assertIn(f"<p>{description}", html)

    def test_visit_search_copy_uses_current_municipalities_and_photo_coverage(self) -> None:
        records = [
            {"id": "1", "city": "所沢市"},
            {"id": "2", "city": "川越市"},
        ]
        for photo_count, wording in (
            (0, "一覧と地図"),
            (1, "投稿されている現地写真と地図"),
            (2, "現地写真と地図"),
        ):
            with self.subTest(photo_count=photo_count):
                title, description, _ = MODULE._prefecture_seo(
                    "埼玉県", 2, records, photo_count=photo_count,
                )
                self.assertIn(wording + "で設置場所を確認", description)
                self.assertIn("川越市", description)
                self.assertNotIn("すべて所沢市", description)
                self.assertEqual(
                    "現地写真つき" in title, photo_count == 2,
                )

    def test_visit_search_copy_preserves_other_prefectures_and_pending_lids(self) -> None:
        self.assertEqual(MODULE._visit_search_intro("宮城県", 1, [{"city": "仙台市"}], 1), "")
        self.assertEqual(MODULE._visit_search_intro("埼玉県", 0, [], 0), "")
        self.assertEqual(MODULE._visit_search_intro("埼玉県", 1, [{}], 0), "")
        self.assertEqual(MODULE._visit_search_intro(
            "埼玉県", 1, [{"city": "所沢市", "installed": False}], 1,
        ), "")
        self.assertEqual(MODULE._visit_search_intro(
            "神奈川県", 1, [{"city": "横浜市", "installed": False}], 1,
        ), "")

    def test_kanagawa_search_copy_tracks_photos_and_new_municipalities(self) -> None:
        records = [
            {"id": "1", "city": "横浜市", "pokemons": ["ピカチュウ"]},
            {"id": "2", "city": "川崎市", "pokemons": ["コダック"]},
        ]
        for photo_count, wording in (
            (0, "一覧・住所・地図"),
            (1, "投稿されている現地写真・住所・地図"),
            (2, "現地写真・住所・地図"),
        ):
            with self.subTest(photo_count=photo_count):
                _, description, _ = MODULE._prefecture_seo(
                    "神奈川県", 2, records, photo_count=photo_count,
                )
                self.assertIn(wording + "をまとめて確認", description)
                self.assertIn("ピカチュウ・コダックが描かれた", description)
                self.assertIn("川崎市", description)
                self.assertNotIn("すべて横浜市", description)

    def test_single_municipality_intro_omits_repeated_coverage_and_trivia(self) -> None:
        for prefecture, city in (("神奈川県", "横浜市"), ("埼玉県", "所沢市")):
            with self.subTest(prefecture=prefecture):
                records = [
                    {"id": "9001", "prefecture": prefecture, "city": city, "pokemons": ["ピカチュウ"]},
                    {"id": "9002", "prefecture": prefecture, "city": city, "pokemons": ["コダック"]},
                ]
                coverage = MODULE.prefecture_coverage(records)[prefecture]
                trivia = {"municipality_count": 1, "trivia": [
                    {"type": "single_municipality", "text": f"県内2枚のポケふたはすべて{city}にあります"},
                    {"type": "pokemon", "text": "ピカチュウに会えます"},
                ]}
                intro = MODULE._hero_intro(
                    prefecture, 2, trivia, coverage, [], records=records, photo_count=2,
                )
                self.assertEqual(intro.count(city), 1)
                self.assertNotIn("市町村のうち", intro)
                self.assertNotIn("自治体に広がっています", intro)
                self.assertIn("ピカチュウに会えます。", intro)
                if prefecture == "神奈川県":
                    self.assertIn("現地写真・住所・地図をまとめて確認", intro)
                    title, _, _ = MODULE._prefecture_seo(prefecture, 2, records, photo_count=2)
                    self.assertEqual(title, "神奈川のポケふた2枚はどこ？横浜市の場所一覧・地図")

    def test_default_title_says_photos_only_when_every_lid_has_one(self) -> None:
        """全部の蓋に現地写真がある県だけ、検索結果で公式と違う点（写真つきで1ページ）を出す。"""
        records = [{"id": "1", "prefecture": "三重県"}, {"id": "2", "prefecture": "三重県"}]
        title, description, _ = MODULE._prefecture_seo("三重県", 2, records, photo_count=2)
        self.assertEqual(title, "三重県のポケふた全2枚｜現地写真つき地図・一覧")
        self.assertTrue(description.startswith("三重県のポケふた全2枚を、訪れた人が撮った現地写真つきで"))
        title, description, _ = MODULE._prefecture_seo("三重県", 2, records, photo_count=1)
        self.assertEqual(title, "三重県のポケふた2枚｜設置場所マップ・ポケモン一覧")
        self.assertNotIn("現地写真", description)
        # 個別に調整した県（北海道）と、市町村名を出す県（秋田）は写真がそろっても変えない
        title, _, _ = MODULE._prefecture_seo("北海道", 2, records, photo_count=2)
        self.assertNotIn("現地写真つき", title)
        title, _, _ = MODULE._prefecture_seo(
            "秋田県", 1, [{"id": "1", "prefecture": "秋田県", "city": "男鹿市", "pokemons": []}], photo_count=1
        )
        self.assertNotIn("現地写真つき", title)

    def test_related_links_skip_prefectures_without_any_pokefuta(self) -> None:
        """行き止まりから行き止まりへ送らない。

        大分県の「近くの都道府県」には熊本県が並んでいたが、どちらも0枚で
        実測の engagementRate は 0.283 / 0.298。0枚の県はリンクから外す。
        """
        html = MODULE.build_page(
            "大分県", "oita", [], None, self.pokemon_slugs, self.trivia["大分県"],
            empty_prefectures={"熊本県", "大分県"},
        )
        self.assertNotIn('href="/prefectures/kumamoto/"', html)
        self.assertIn('href="/prefectures/fukuoka/"', html)

    def test_related_links_list_every_neighbour_when_not_told_otherwise(self) -> None:
        """除外集合を渡さない呼び出しは従来どおり地方の全県を並べる。"""
        html = MODULE.build_page(
            "大分県", "oita", [], None, self.pokemon_slugs, self.trivia["大分県"],
        )
        self.assertIn('href="/prefectures/kumamoto/"', html)

    def test_related_section_disappears_when_every_neighbour_is_empty(self) -> None:
        """近隣が全部0枚なら、見出しだけ残さずセクションごと消す。"""
        html = MODULE.build_page(
            "大分県", "oita", [], None, self.pokemon_slugs, self.trivia["大分県"],
            empty_prefectures={
                "福岡県", "佐賀県", "長崎県", "熊本県", "宮崎県", "鹿児島県", "沖縄県", "大分県",
            },
        )
        self.assertNotIn('id="related-heading"', html)
        # 行き先が全滅しても、全国/現在地の導線は残る
        self.assertIn('id="journey-heading"', html)

    def test_prefecture_with_only_planned_pokefuta_keeps_the_map(self) -> None:
        """設置予定レコードがある県では地図に意味があるので、空扱いにしない。"""
        planned = [
            {
                "id": "9100", "prefecture": "群馬県", "city": "高崎市",
                "lat": 36.3, "lng": 139.0, "pokemons": ["ピカチュウ"],
                "installed": False,
            }
        ]
        html = MODULE.build_page(
            "群馬県", "gunma", planned, None, self.pokemon_slugs, self.trivia["群馬県"],
        )
        self.assertIn('id="map-heading"', html)
        self.assertIn('id="prefecture-map"', html)
        self.assertIn("設置予定地を地図で見る", html)
        self.assertNotIn("投稿するポケふたを選ぶ", html)

    def test_hero_has_lid_photos_instead_of_summary(self) -> None:
        """ヒーロー右の「サマリー」（〇〇では N自治体で M枚…）は本文・集計と同じことを言うだけだったので、蓋の写真に置き換えた。"""
        records = [r for r in self.records if r.get("prefecture") == "長野県"]
        html = MODULE.build_page(
            "長野県",
            "nagano",
            records,
            MODULE.build_rankings(self.records)["長野県"],
            self.pokemon_slugs,
            self.trivia["長野県"],
        )
        hero = html[html.index('<header class="hero prefecture-hero">'):html.index("</header>")]
        self.assertNotIn('class="hero-summary"', hero)
        self.assertNotIn("サマリー", hero)
        self.assertIn('class="hero-side"><div class="hero-photos"', hero)
        self.assertLess(hero.index('class="hero-heading"'), hero.index('class="hero-main"'))

    def test_hero_without_photos_has_no_side_column(self) -> None:
        records = [{"id": "no-photo", "prefecture": "長野県", "city": "A市",
                    "pokemons": ["ピカチュウ"], "lat": 36.0, "lng": 138.0}]
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(MODULE, "ROOT", Path(directory)):
                html = MODULE.build_page("長野県", "nagano", records, 1, self.pokemon_slugs, None)
        self.assertNotIn('class="hero-side"', html)

    def test_manhole_card_shows_preinstall_badge(self) -> None:
        records = [
            {
                "id": "9001",
                "city": "岡谷",
                "pokemons": ["ピカチュウ"],
                "installed": False,
                "installation_note": "2026年8月上旬までに設置予定。",
            }
        ]
        html = MODULE._manhole_cards(records)
        self.assertIn(
            '<span class="manhole-preinstall-badge">🚧 設置前</span>', html
        )
        self.assertIn("設置後に投稿可能", html)
        self.assertNotIn("pokefuta.com/upload", html)

    def test_manhole_card_normal_has_no_preinstall_badge(self) -> None:
        # installed absent and installed True must both be treated as installed.
        records = [
            {"id": "9002", "city": "岡谷", "pokemons": ["ピカチュウ"]},
            {"id": "9003", "city": "伊那", "pokemons": ["イーブイ"], "installed": True},
        ]
        html = MODULE._manhole_cards(records)
        self.assertNotIn("manhole-preinstall-badge", html)

    def test_photo_section_adapts_to_inventory_without_changing_template(self) -> None:
        records = [
            {
                "id": "9001",
                "prefecture": "北海道",
                "city": "写真あり町",
                "pokemons": ["ロコン"],
                "lat": 43.0,
                "lng": 141.0,
            },
            {
                "id": "9002",
                "prefecture": "北海道",
                "city": "写真なし町",
                "pokemons": ["ピカチュウ"],
                "lat": 44.0,
                "lng": 142.0,
            },
        ]
        photos = {
            "9001": {
                "url": "https://images.pokefuta.com/photos/9001.jpg",
                "created_at": "2026-07-20T00:00:00Z",
                "display_name": "旅人",
                "public_user_id": "6096691c-eeda-4e73-8401-a11274868ede",
            }
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "dataset" / "manhole" / "image" / "9001_latest.jpeg"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"test image")
            with mock.patch.object(MODULE, "ROOT", root):
                html = MODULE.build_page(
                    "北海道", "hokkaido", records, 1, self.pokemon_slugs, None,
                    photos=photos,
                )
        self.assertIn("1<span> / 2地点</span>", html)
        self.assertIn('aria-valuenow="50"', html)
        self.assertIn('loading="lazy" decoding="async" width="640" height="480"', html)
        self.assertIn("旅人さんの投稿", html)
        self.assertIn(
            'href="https://pokefuta.com/users/'
            '6096691c-eeda-4e73-8401-a11274868ede/visits?from=data&amp;pref=hokkaido"',
            html,
        )
        self.assertIn('class="photo-card-poster"', html)
        self.assertIn("写真未掲載のポケふたは1地点", html)
        self.assertIn("最初の写真を投稿", html)
        self.assertIn("manhole_id=9002&amp;from=data", html)
        self.assertIn('data-photo-state="missing"', html)
        self.assertIn("const markerClass = point.is_preinstall", html)
        self.assertIn("html: '<div class=\"prefecture-marker ' + markerClass", html)
        self.assertIn("point.name + 'のポケふた'", html)
        # 県のページの点には order が無いので番号は付かない
        self.assertIn("const orderBadge = point.order", html)
        self.assertNotIn('"order":', html)
        self.assertIn("? '設置予定'", html)

    def test_photo_and_contribution_cards_use_the_display_name(self) -> None:
        # 公式の city（「台東区上野」）だけだと同じ自治体の蓋が見分けられないので、
        # 一覧と同じ正本の名前を出す
        records = [
            {"id": "9101", "prefecture": "東京都", "city": "台東区上野",
             "title": "東京都/台東区上野", "place_label": "台東区上野 国立科学博物館",
             "pokemons": ["ソーナノ"], "lat": 35.71, "lng": 139.77},
            {"id": "9102", "prefecture": "東京都", "city": "台東区上野",
             "title": "東京都/台東区上野", "place_label": "台東区上野 東京国立博物館",
             "pokemons": ["ドーミラー"], "lat": 35.72, "lng": 139.77},
        ]
        photos = {"9101": {"url": "https://images.pokefuta.com/photos/9101.jpg",
                           "created_at": "2026-07-20T00:00:00Z"}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "dataset" / "manhole" / "image" / "9101_latest.jpeg"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"test image")
            with mock.patch.object(MODULE, "ROOT", root):
                html = MODULE.build_page(
                    "東京都", "tokyo", records, 1, self.pokemon_slugs, None,
                    photos=photos,
                )
        self.assertIn("<strong>台東区上野 国立科学博物館</strong><small>ソーナノ</small>", html)
        self.assertIn('alt="台東区上野 国立科学博物館のポケふた投稿写真"', html)
        self.assertIn("<span>写真募集中</span><strong>台東区上野 東京国立博物館</strong>", html)
        self.assertIn('"name": "台東区上野 東京国立博物館"', html)

    def test_map_legend_lists_only_the_pins_drawn_as_dots(self) -> None:
        """写真のあるピンは蓋の切り抜きなので凡例に載せない。全部切り抜きなら凡例も現地写真欄も出さない。"""
        def record(mid: str, installed: bool = True) -> dict:
            return {"id": mid, "prefecture": "北海道", "city": "札幌市",
                    "pokemons": ["ピカチュウ"], "lat": 43.0, "lng": 141.0,
                    "installed": installed}

        def render(records: list[dict], photo_ids: list[str], lid_ids: list[str]) -> str:
            photos = {
                mid: {"url": f"https://images.pokefuta.com/photos/{mid}.jpg",
                      "created_at": "2026-07-20T00:00:00Z"}
                for mid in photo_ids
            }
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                image_dir = root / "dataset" / "manhole" / "image"
                image_dir.mkdir(parents=True)
                # 取込は代表写真の _latest を必ず作り、蓋の枠が取れたものだけ _lid も作る
                for mid in photo_ids:
                    (image_dir / f"{mid}_latest.jpeg").write_bytes(b"test image")
                    if mid in lid_ids:
                        (image_dir / f"{mid}_lid.jpeg").write_bytes(b"test image")
                with mock.patch.object(MODULE, "ROOT", root):
                    return MODULE.build_page(
                        "北海道", "hokkaido", records, len(records), self.pokemon_slugs,
                        None, photos=photos,
                    )

        html = render([record("1"), record("2")], ["1", "2"], ["1", "2"])
        self.assertNotIn('class="map-legend"', html)
        self.assertNotIn('id="prefecture-photos"', html)
        self.assertIn('"tile_url": "/manhole/image/1_lid_180.webp"', html)
        self.assertIn('prefecture-marker clip', html)

        mixed = render([record("1"), record("2"), record("3", installed=False)], ["1"], ["1"])
        self.assertNotIn("legend-dot has-photo", mixed)
        self.assertIn('<i class="legend-dot needs-photo"></i>写真募集中', mixed)
        self.assertIn('<i class="legend-dot preinstall"></i>設置予定', mixed)
        self.assertIn('id="prefecture-photos"', mixed)

        # 蓋の枠が無い写真（_latest だけ）も一覧タイルと同じ _latest を丸く出す
        latest_only = render([record("1"), record("2")], ["1"], [])
        self.assertIn('"tile_url": "/manhole/image/1_latest_180.webp"', latest_only)
        self.assertNotIn("legend-dot has-photo", latest_only)

    def test_every_shared_map_receives_photo_icons_without_caller_tile_urls(self) -> None:
        points = [
            {"id": "1", "photo_url": "https://example.com/1.jpeg"},
            {"id": "2", "photo_url": "https://example.com/2.jpeg"},
            {"id": "3", "photo_url": ""},
            {"id": "4", "photo_url": "https://example.com/4.jpeg", "is_preinstall": True},
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            images = root / "dataset/manhole/image"
            images.mkdir(parents=True)
            (images / "1_lid.jpeg").write_bytes(b"image")
            with mock.patch.object(MODULE, "ROOT", root):
                for prefix in ("prefecture", "municipality", "trip", "feature"):
                    script = MODULE._map_script(points, "", prefix)
                    rendered = json.loads(re.search(r"const points = (.*);", script).group(1))
                    self.assertEqual("/manhole/image/1_lid_180.webp", rendered[0]["tile_url"])
                    # 切り抜きが無い写真は 720px の JPEG を読まずにピンのまま（凡例は緑の点）
                    self.assertEqual("", rendered[1]["tile_url"])
                    self.assertEqual("", rendered[2]["tile_url"])
                    self.assertEqual("", rendered[3]["tile_url"])
                legend = MODULE.map_legend_html(points)
        self.assertNotIn("tile_url", points[0])
        self.assertIn("legend-dot has-photo", legend)
        self.assertIn("legend-dot needs-photo", legend)
        self.assertIn("legend-dot preinstall", legend)

    def test_map_script_keeps_tile_urls_given_by_the_caller(self) -> None:
        """凡例を作った呼び出し元の tile_url を上書きしない（凡例と地図を食い違わせない）。"""
        points = [{"id": "1", "photo_url": "https://example.com/1.jpeg", "tile_url": ""}]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            images = root / "dataset/manhole/image"
            images.mkdir(parents=True)
            (images / "1_lid.jpeg").write_bytes(b"image")
            with mock.patch.object(MODULE, "ROOT", root):
                script = MODULE._map_script(points, "")
        rendered = json.loads(re.search(r"const points = (.*);", script).group(1))
        self.assertEqual("", rendered[0]["tile_url"])

    def test_map_legend_omits_states_drawn_as_photos(self) -> None:
        points = [{"id": "1", "photo_url": "https://example.com/1.jpeg", "tile_url": "/manhole/image/1_lid_180.webp"}]
        self.assertEqual("", MODULE.map_legend_html(points))
        points.append({"id": "2", "photo_url": "", "tile_url": ""})
        legend = MODULE.map_legend_html(points, aria_label="Map legend")
        self.assertIn('aria-label="Map legend"', legend)
        self.assertIn("legend-dot needs-photo", legend)
        self.assertNotIn("legend-dot has-photo", legend)

    def test_hero_shows_lid_photos_one_per_municipality_first(self) -> None:
        records = [
            {"id": mid, "prefecture": "北海道", "city": city, "pokemons": ["ピカチュウ"],
             "lat": 43.0, "lng": 141.0}
            for mid, city in (("1", "A市"), ("2", "A市"), ("3", "A市"), ("4", "B町"), ("5", "C村"))
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image_dir = root / "dataset" / "manhole" / "image"
            image_dir.mkdir(parents=True)
            for mid in ("1", "2", "3", "4"):
                (image_dir / f"{mid}_lid.jpeg").write_bytes(b"test image")
            with mock.patch.object(MODULE, "ROOT", root):
                hero = MODULE._hero_photos(records)
                self.assertEqual("", MODULE._hero_photos([{"id": "5", "city": "C村"}]))
        # A市・B町を1枚ずつ（写真の無い C村は飛ばす）→ 残りを A市から
        self.assertEqual(
            ["1", "4", "2", "3"],
            re.findall(r'href="/manholes/(\d+)/"', hero),
        )
        self.assertIn('data-count="4"', hero)
        self.assertIn('data-surface="hero_photos"', hero)

    def test_municipality_guide_has_no_jump_buttons(self) -> None:
        records = [r for r in self.records if r.get("prefecture") == "徳島県"]
        html = MODULE._municipality_guide("徳島県", records)
        self.assertIn("市町村別の設置枚数", html)
        self.assertNotIn("場所一覧を見る", html)
        self.assertNotIn("地図を見る", html)

    def test_photo_section_zero_inventory_invites_first_contribution(self) -> None:
        records = [
            {"id": "1", "city": "A市", "pokemons": ["イーブイ"]},
            {"id": "2", "city": "B市", "pokemons": ["ロコン"]},
        ]
        html = MODULE._photo_section("宮崎県", "miyazaki", records, {})
        self.assertIn('aria-valuenow="0"', html)
        self.assertIn("最初の1枚を募集中", html)
        self.assertEqual(2, html.count('class="contribution-card"'))
        self.assertNotIn("photo-showcase-grid", html)

    def test_photo_section_says_nothing_extra_when_every_pokefuta_has_a_photo(
        self,
    ) -> None:
        """掲載率100%の県で「すべてのポケふたに現地写真があります」の帯を出さない。

        掲載率バーが 100% を出しているところへ同じことを文章で重ねており、
        帯の CTA もヒーローの「投稿するポケふたを選ぶ」と同じ #manhole-list
        行きだった。"""
        records = [{"id": "9001", "city": "A市", "pokemons": ["イーブイ"]}]
        photos = {
            "9001": {
                "url": "https://images.pokefuta.com/photos/9001.jpg",
                "created_at": "2026-07-20T00:00:00Z",
            }
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "dataset" / "manhole" / "image" / "9001_latest.jpeg"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"test image")
            with mock.patch.object(MODULE, "ROOT", root):
                html = MODULE._photo_section("宮崎県", "miyazaki", records, photos)
        self.assertIn('aria-valuenow="100"', html)
        self.assertNotIn("すべてのポケふたに現地写真があります", html)
        self.assertNotIn("contribution-panel", html)

    def test_photo_section_shows_every_photo_up_to_two_rows(self) -> None:
        """滋賀県（5枚すべて写真あり）で現地写真が4枚しか出ていなかった。

        8枚までは全部並べ、それを超える分は下の一覧に任せる。"""
        records = [{"id": str(9100 + i), "city": "A市"} for i in range(10)]
        photos = {
            r["id"]: {"created_at": "2026-07-20T00:00:00Z"} for r in records
        }
        with mock.patch.object(MODULE, "_photo_asset_url", return_value="/x.jpeg"):
            five = MODULE._photo_section("滋賀県", "shiga", records[:5], photos)
            ten = MODULE._photo_section("滋賀県", "shiga", records, photos)
        self.assertEqual(5, five.count('<article class="photo-card">'))
        # 4列×2段。定数から期待値を取ると上限を変えても通ってしまうので数字で固定する
        self.assertEqual(8, ten.count('<article class="photo-card">'))

    def test_manhole_card_is_a_photo_first_tile(self) -> None:
        """一覧カードは写真館のタイルと同じ「写真が主役・タイル全体が詳細リンク」。

        丸い72pxサムネ＋「詳細／地図で開く／写真を追加」の3ボタンだった頃の
        名残（カード内の「詳細」ボタン）が戻ってこないように固定する。"""
        records = [
            {
                "id": "9001",
                "city": "A市",
                "pokemons": ["イーブイ"],
                "lat": 31.9,
                "lng": 131.4,
            }
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "dataset" / "manhole" / "image" / "9001_latest.jpeg"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"test image")
            with mock.patch.object(MODULE, "ROOT", root):
                html = MODULE._manhole_cards(records, {}, "miyazaki")
        self.assertIn('width="720" height="720"', html)
        self.assertIn('class="manhole-shade"', html)
        self.assertIn('data-surface="manhole_card"', html)
        self.assertNotIn(">詳細</a>", html)
        # 使われている導線（地図8千件／投稿5百件規模）はタイルに残す。
        self.assertIn("経路案内", html)
        self.assertIn("写真を投稿", html)

    def test_untrusted_photo_url_is_not_rendered(self) -> None:
        records = [{"id": "9901", "city": "A市", "pokemons": ["イーブイ"]}]
        html = MODULE._photo_section(
            "宮崎県", "miyazaki", records,
            {"9901": {"url": "javascript:alert(1)", "created_at": "2026-07-20"}},
        )
        self.assertNotIn("javascript:", html)
        self.assertIn("写真未掲載のポケふたは1地点", html)

    def test_remote_photo_url_is_not_used_without_local_asset(self) -> None:
        record = {"id": "9902", "city": "A市"}
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(MODULE, "ROOT", Path(directory)):
                self.assertEqual(
                    "",
                    MODULE._photo_asset_url(
                        record,
                        {"url": "https://example.r2.cloudflarestorage.com/photo.jpg"},
                    ),
                )

    def test_preinstall_records_are_map_points_without_photo_ctas(self) -> None:
        records = [
            {
                "id": "installed",
                "city": "設置済み市",
                "pokemons": ["イーブイ"],
                "lat": 35.0,
                "lng": 139.0,
            },
            {
                "id": "preinstall",
                "city": "設置前市",
                "pokemons": ["ロコン"],
                "lat": 36.0,
                "lng": 140.0,
                "installed": False,
            },
        ]
        html = MODULE.build_page(
            "長野県", "nagano", records, 1, self.pokemon_slugs, None,
        )
        self.assertIn("0<span> / 1地点</span>", html)
        self.assertIn("写真未掲載のポケふたは1地点", html)
        self.assertNotIn("manhole_id=preinstall", html)
        points_json = html.split("const points = ", 1)[1].split(";", 1)[0]
        points = __import__("json").loads(points_json)
        self.assertEqual(
            ["installed", "preinstall"],
            [point["id"] for point in points],
        )
        preinstall = next(point for point in points if point["id"] == "preinstall")
        self.assertTrue(preinstall["is_preinstall"])
        self.assertEqual("", preinstall["photo_url"])
        self.assertIn('<i class="legend-dot preinstall"></i>設置予定', html)
        self.assertIn("const uploadHtml = point.is_preinstall", html)
        self.assertIn("point.is_preinstall ? ' preinstall-actions' : ''", html)
        self.assertIn("設置後に写真を投稿できます", html)

    def test_preinstall_only_prefecture_prioritizes_planned_map(self) -> None:
        records = [
            {
                "id": "planned",
                "city": "設置予定市",
                "pokemons": ["ロコン"],
                "lat": 36.0,
                "lng": 140.0,
                "installed": False,
            }
        ]
        html = MODULE.build_page(
            "長野県", "nagano", records, 1, self.pokemon_slugs, None,
        )
        hero = html[html.index('<header class="hero prefecture-hero">'):html.index("</header>")]
        self.assertIn('href="#prefecture-map"', hero)
        self.assertIn("設置予定地を地図で見る", hero)
        self.assertNotIn('href="#manhole-list"', hero)
        self.assertIn("設置予定を確認して、次の行き先を探す", html)

    def test_attribute_values_are_escaped_and_click_surfaces_are_distinct(self) -> None:
        html = MODULE._manhole_cards(
            [{"id": 'bad"id', "city": '引用符"市', "pokemons": ["イーブイ"]}],
            slug="test",
        )
        self.assertIn('data-manhole-id="bad&quot;id"', html)
        self.assertIn('data-content-id="bad&quot;id"', html)
        self.assertIn('data-surface="manhole_card"', html)
        self.assertIn('data-surface="manhole_actions"', html)
        self.assertNotIn('data-manhole-id="bad"id"', html)

    def test_downloaded_photo_asset_is_preferred_over_r2_original(self) -> None:
        record = next((
            record for record in self.records
            if str(record.get("id")) in self.photos
            and (MODULE.ROOT / "dataset" / "manhole" / "image" /
                 f"{record['id']}_latest.jpeg").exists()
        ), None)
        if record is None:
            self.skipTest("downloaded photo fixture is unavailable")
        manhole_id = str(record["id"])
        asset_url = MODULE._photo_asset_url(record, self.photos[manhole_id])
        self.assertEqual(f"/manhole/image/{manhole_id}_latest.jpeg", asset_url)
        self.assertNotIn("r2.cloudflarestorage.com", asset_url)

    def test_tied_counts_share_rank(self) -> None:
        records = [
            {"id": "1", "status": "active", "prefecture": "青森県"},
            {"id": "2", "status": "active", "prefecture": "岩手県"},
            {"id": "3", "status": "active", "prefecture": "宮城県"},
            {"id": "4", "status": "active", "prefecture": "宮城県"},
        ]
        ranks = MODULE.build_rankings(records)
        self.assertEqual(1, ranks["宮城県"])
        self.assertEqual(2, ranks["青森県"])
        self.assertEqual(2, ranks["岩手県"])
        self.assertIsNone(ranks["秋田県"])


class PrefecturePageDeployContractTest(unittest.TestCase):
    """Stable deploy gate that does not depend on daily production counts."""

    def test_synthetic_prefecture_page_contract(self) -> None:
        records = [
            {
                "id": "contract-1",
                "status": "active",
                "prefecture": "北海道",
                "city": "札幌市",
                "pokemons": ["ピカチュウ"],
                "lat": 43.0,
                "lng": 141.0,
            }
        ]
        html = MODULE.build_page(
            "北海道", "hokkaido", records, 1, {"ピカチュウ": "pikachu"}, None,
        )
        for expected in (
            '<link rel="canonical" href="https://data.pokefuta.com/prefectures/hokkaido/">',
            '<h1>北海道のポケふた最新1枚</h1>',
            'id="prefecture-map"',
            'id="prefecture-photos"',
            'id="manhole-list"',
            "prefecture_photo_upload_start",
            "prefecture_map_pin_click",
            "prefecture_scroll_depth",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, html)
        self.assertIn("window.removeEventListener('scroll', reportScrollDepth)", html)

    def test_synthetic_generation_writes_all_prefectures(self) -> None:
        records = [
            {
                "id": "contract-1",
                "status": "active",
                "prefecture": "北海道",
                "city": "札幌市",
                "pokemons": ["ピカチュウ"],
                "lat": 43.0,
                "lng": 141.0,
            }
        ]
        with tempfile.TemporaryDirectory() as directory:
            count = MODULE.generate_all(
                records,
                {"ピカチュウ": "pikachu"},
                {},
                Path(directory),
            )
            self.assertEqual(47, count)
            self.assertEqual(47, len(list(Path(directory).glob("*/index.html"))))

    def test_generate_all_also_writes_the_prefectures_index_page(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            MODULE.generate_all(
                [
                    {
                        "id": "contract-1",
                        "status": "active",
                        "prefecture": "北海道",
                        "city": "札幌市",
                        "pokemons": ["ピカチュウ"],
                        "lat": 43.0,
                        "lng": 141.0,
                    }
                ],
                {"ピカチュウ": "pikachu"},
                {},
                output,
            )
            index_html = (output / "index.html").read_text(encoding="utf-8")
            self.assertIn('<link rel="canonical" href="https://data.pokefuta.com/prefectures/">', index_html)
            self.assertIn('href="/prefectures/hokkaido/"', index_html)


class RecordDateTest(unittest.TestCase):
    def test_timezone_suffixed_value_round_trips(self) -> None:
        result = MODULE._record_date({"first_seen": "2026-01-01T00:00:00Z"})
        self.assertIsNotNone(result.tzinfo)

    def test_naive_value_is_coerced_to_utc_instead_of_crashing_comparisons(self) -> None:
        """first_seen/added_at/last_updated が (誤って) タイムゾーン無しで
        入ってきても、tz-aware な cutoff との比較で
        TypeError: can't compare offset-naive and offset-aware datetimes
        にならないこと。"""
        result = MODULE._record_date({"first_seen": "2026-01-01T00:00:00"})
        self.assertIsNotNone(result.tzinfo)
        cutoff = datetime.now(MODULE.JST) - MODULE.timedelta(days=30)
        self.assertFalse(result >= cutoff)  # does not raise


class AtlasPreviewTest(unittest.TestCase):
    def test_47_boundaries_match_search_and_untitled_prefectures(self):
        shapes = json.loads((MODULE.ROOT / "apps/web/assets/pref-atlas-map.json").read_text())
        rows = MODULE._atlas_rows({}, {}, {})
        self.assertEqual([r["prefecture"] for r in rows], MODULE.PREFECTURE_ORDER)
        self.assertEqual(set(shapes), set(MODULE.PREFECTURE_ORDER))
        self.assertTrue(all(path.startswith("M") and path.endswith("Z") for path in shapes.values()))
        self.assertTrue(all(not r["lids"] for r in rows))

    def test_search_includes_pokemon_omitted_from_short_table(self):
        names = [f"ポケモン{i}" for i in range(9)]
        rows = MODULE._atlas_rows(
            {"東京都": [{"id": i, "pokemons": [name]} for i, name in enumerate(names, 1)]},
            {}, {names[-1]: "last"},
        )
        row = next(r for r in rows if r["prefecture"] == "東京都")
        self.assertEqual(row["lids"]["9"], [names[-1]])
        self.assertEqual(row["links"][names[-1]], "last")
        self.assertFalse(row["oshi"])

    def test_assets_are_opt_in_and_separate_from_previous_tests(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            MODULE.generate_all([{"id":"1", "prefecture":"東京都", "city":"町田市", "installed":True}],
                                {}, {}, out, experiment="off")
            self.assertEqual(47, len(json.loads((out / "atlas.json").read_text())))
            self.assertIn("const atlas = false", (out / "yamanashi/index.html").read_text())
            self.assertIn("const atlas = true", (out / "tokyo/index.html").read_text())
            for path in (out, out / "tokyo"):
                html = (path / "index.html").read_text()
                self.assertIn("pokefuta:atlas:v1", html)
                self.assertLess(html.index("if (!initial) return;"), html.index("import('/assets/pref-atlas.js')"))
                self.assertNotIn('src="/assets/pref-atlas.js"', html)
                self.assertNotIn("window.PrefTest", html)


class PrefectureExperimentTest(unittest.TestCase):
    def test_preview_is_separate_from_random_assignment(self):
        with tempfile.TemporaryDirectory() as tmp:
            MODULE.generate_all([{"id": "1", "prefecture": "東京都", "city": "町田市"}],
                                {}, {}, Path(tmp), experiment="off")
            html = (Path(tmp) / "tokyo/index.html").read_text()
            self.assertIn("pokefuta:trip-preview:v1", html)
            self.assertNotIn('<iframe', html)
            self.assertNotIn('window.PrefTest', html)

    def test_detail_expiry(self) -> None:
        end = MODULE.DETAIL_EXPERIMENT_END
        with mock.patch.object(MODULE, "PREFECTURE_EXPERIMENT", "detail"):
            self.assertEqual("detail", MODULE.active_experiment(end - MODULE.timedelta(seconds=1)))
            self.assertEqual("off", MODULE.active_experiment(end))
        self.assertIn(end.isoformat(), MODULE._experiment_page("</head>", "detail", {}))

    def test_opt_in_one_surface_at_a_time(self) -> None:
        records = [{"id": "1", "prefecture": "東京都", "city": "町田市"}]
        for mode in ("off", "index", "detail"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                output = Path(tmp)
                MODULE.generate_all(records, {}, {}, output, experiment=mode)
                for surface, path in (("index", ""), ("detail", "tokyo"), ("empty", "yamanashi")):
                    html = (output / path / "index.html").read_text(encoding="utf-8")
                    self.assertEqual(1, html.count("<!-- adsense:prefecture -->"))
                    self.assertEqual(1, html.count("window.PokefutaAnalytics.init("))
                    if mode != surface:
                        self.assertNotIn("PrefTest", html)
                        self.assertNotIn("pref-photo-style", html)
                        continue
                    self.assertIn(f'<script data-surface="{surface}">', html)
                    self.assertIn('id="pref-photo-style" media="not all"', html)
                    self.assertLess(html.index("</main>"), html.index("window.PrefTest?.render("))
                    self.assertLess(html.index("window.PokefutaAnalytics.init("), html.index("window.PrefTest?.measure("))

    def test_cover_prefers_local_pokemon_and_skips_planned(self) -> None:
        records = {"三重県": [
            {"id": "1", "pokemons": ["ミジュマル"], "installed": False},
            {"id": "2", "pokemons": ["ピカチュウ"]},
            {"id": "3", "pokemons": ["ミジュマル"]},
        ]}
        photos = {str(i): {"created_at": f"2026-12-0{4-i}"} for i in range(1, 4)}
        with mock.patch.object(MODULE, "_photo_asset_url", return_value="/x.jpeg"):
            html = MODULE.build_index_page(
                records, photos, oshi={"三重県": {"pokemon": ["ミジュマル"], "role": "応援"}}, experiment=True,
            )
        self.assertIn('window.PrefTest?.render({"mie": 1})', html)

    def test_detail_preview_links_to_first_card(self) -> None:
        rows = [{"city": "町田市", "id": "8"}, {"city": "台東区", "id": "3"}, {"city": "町田市", "id": "5"}]
        html = MODULE._list_breakdown(rows)
        self.assertIn('href="#manhole-5"', html)
        self.assertNotIn('href="#manhole-8"', html)

    def test_city_links_group_tokyo_districts(self) -> None:
        rows = [{"prefecture": "東京都", "city": city, "id": str(i)}
                for i, city in enumerate(["台東区上野", "台東区"])]
        html = MODULE._list_breakdown(rows)
        self.assertIn("市区町村から探す（1）", html)
        self.assertNotIn("上野", html)

    def test_city_links_include_equal_counts_and_exclude_planned(self) -> None:
        rows = [{"city": "A市", "id": "1"}, {"city": "B市", "id": "2"},
                {"city": "C市", "id": "3", "installed": False}]
        html = MODULE._list_breakdown(rows)
        self.assertIn('href="#manhole-1"', html)
        self.assertIn('href="#manhole-2"', html)
        self.assertNotIn("C市", html)
        self.assertIn('href="#manhole-1"', MODULE._list_breakdown(rows[:1]))

    def test_next_stops_only_uses_installed_coordinates(self) -> None:
        rows = [{"id": str(i), "lat": 35, "lng": 135 + i / 100} for i in range(6)]
        rows[1]["installed"] = False
        rows.append({"id": "6"})
        nearby = MODULE._next_stops(rows)
        self.assertEqual(["2", "3", "4"], [mid for mid, meters in nearby["0"]])
        self.assertNotIn("6", nearby)
        self.assertAlmostEqual(1822, nearby["0"][0][1], delta=5)
        self.assertEqual({}, MODULE._next_stops(rows[:2]))


class BuildIndexPageTest(unittest.TestCase):
    def setUp(self) -> None:
        # 空の都道府県はこの一覧から非表示になるので（本物のデータで
        # あれば0件の都道府県だけの回帰テストは別途用意する）、既定の
        # フィクスチャは全都道府県に最低1件ずつ持たせておく。
        self.records_by_pref = {
            name: [{"id": f"dummy-{name}"}] for name in MODULE.PREFECTURE_ORDER
        }
        self.records_by_pref["三重県"] = [{"id": "1"}, {"id": "2"}]

    def test_completion_board_is_gone_but_card_badges_and_meta_remain(self) -> None:
        # 上部の「現地写真がそろっていないのは、残りN都道府県」ボードは #531 で
        # 削除した。県カードのバッジと meta description の集計は残す。
        photos = {"dummy-北海道": {}, "1": {}}
        html = MODULE.build_index_page(self.records_by_pref, photos=photos)
        self.assertNotIn("completion-board", html)
        self.assertNotIn("prefectures_completion_click", html)
        self.assertNotIn("現地写真がそろっていないのは", html)
        self.assertIn('<span class="prefecture-complete-badge">写真コンプリート</span>', html)
        self.assertIn('<span class="prefecture-remaining-badge">あと1枚</span>', html)
        self.assertRegex(
            html, r'<meta name="description" content="[^"]*現地写真がそろっているのは1都道府県。'
        )

    def test_links_to_every_prefecture_grouped_by_region(self) -> None:
        html = MODULE.build_index_page(self.records_by_pref)
        for name, slug in MODULE.PREFECTURES:
            with self.subTest(prefecture=name):
                self.assertIn(f'href="/prefectures/{slug}/"', html)
        for region_name, _prefectures in MODULE.REGIONS:
            with self.subTest(region=region_name):
                self.assertIn(f">{region_name}<", html)

    def test_shows_the_installed_count_and_code_per_prefecture(self) -> None:
        html = MODULE.build_index_page(self.records_by_pref)
        self.assertIn(
            '<article class="prefecture-card" data-zukan-card="" data-track="prefectures_index_click" data-destination="mie">'
            '\n      <a class="prefecture-card-main" href="/prefectures/mie/">'
            '\n        <span class="prefecture-code">24</span>'
            '\n        <span class="prefecture-card-name">三重県</span>',
            html,
        )
        self.assertIn('<span class="count-badge">2枚</span>', html)

    def test_prefectures_without_any_manhole_are_hidden_entirely(self) -> None:
        """マンホールが1枚も無い都道府県は一覧に出さない（詳細ページ自体は
        今後の設置に備えて引き続き生成されるが、この一覧からは非表示）。
        上の「ご当地ポケモン一覧」の表は47都道府県すべての行を出すので、カードだけを見る。"""
        records_by_pref = dict(self.records_by_pref)
        records_by_pref["群馬県"] = []
        html = MODULE.build_index_page(records_by_pref)
        self.assertNotIn('data-track="prefectures_index_click" data-destination="gunma"', html)
        self.assertIn('data-track="prefectures_index_click" data-destination="mie"', html)

    def test_a_region_made_entirely_of_empty_prefectures_renders_nothing(self) -> None:
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["三重県"] = [{"id": "1"}]
        html = MODULE.build_index_page(records_by_pref)
        # 三重県の属する「中部」以外の地方見出しは一つも出ない
        for region_name, prefectures in MODULE.REGIONS:
            if "三重県" in prefectures:
                self.assertIn(f">{region_name}<", html)
            else:
                self.assertNotIn(f">{region_name}<", html)

    def test_region_jump_nav_links_to_every_visible_region_only(self) -> None:
        """実機フィードバック: SPだと縦に長いので、上部に地方への
        ジャンプリンクを置く。都道府県が1つも残らない地方は出さない
        （region_section() が空セクションを出さないのと同じ条件）。"""
        html = MODULE.build_index_page(self.records_by_pref)
        nav = re.search(r'<nav class="region-jump-nav"[^>]*>.*?</nav>', html, re.DOTALL)
        self.assertIsNotNone(nav)
        self.assertIn('<a href="#region-mie">近畿</a>', nav.group(0))

    def test_region_jump_nav_omits_a_region_left_entirely_empty(self) -> None:
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["三重県"] = [{"id": "1"}]
        html = MODULE.build_index_page(records_by_pref)
        nav = re.search(r'<nav class="region-jump-nav"[^>]*>(.*?)</nav>', html, re.DOTALL)
        self.assertIsNotNone(nav)
        self.assertEqual('<a href="#region-mie">近畿</a>', nav.group(1))

    def test_shows_a_new_badge_only_for_recently_added_records(self) -> None:
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["三重県"] = [
            {"id": "1", "first_seen": datetime.now(MODULE.JST).isoformat()}
        ]
        html = MODULE.build_index_page(records_by_pref)
        self.assertIn('<span class="prefecture-new-badge">', html)

    def test_gallery_shows_real_thumbnails_when_photos_exist(self) -> None:
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["三重県"] = [{"id": "1", "city": "津市"}]
        photos = {"1": {"created_at": "2026-01-01T00:00:00Z"}}
        # 実リポジトリの dataset/manhole/image に 1_lid.jpeg があっても結果が変わらないよう、タイル画像の選択も固定する
        with mock.patch.object(MODULE, "_photo_asset_url", return_value="/manhole/image/1_latest.jpeg"), \
                mock.patch.object(MODULE, "tile_image_url", return_value=""):
            html = MODULE.build_index_page(records_by_pref, photos)
        self.assertIn(
            '<a class="prefecture-card-photo" href="/manholes/1/" '
            'aria-label="津市のポケふたの詳細を開く">',
            html,
        )
        self.assertIn('src="/manhole/image/1_latest.jpeg"', html)
        self.assertIn(
            '<span class="prefecture-card-photo-city" aria-hidden="true">津市</span>', html
        )

    def test_gallery_prefers_lid_tile_when_it_exists(self) -> None:
        """小さいタイルは蓋でいっぱいの画像（{id}_lid.jpeg）を優先する（manhole_tile_image）。"""
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["三重県"] = [{"id": "1", "city": "津市"}]
        photos = {"1": {"created_at": "2026-01-01T00:00:00Z"}}
        with mock.patch.object(MODULE, "_photo_asset_url", return_value="/manhole/image/1_latest.jpeg"), \
                mock.patch.object(MODULE, "tile_image_url", return_value="/manhole/image/1_lid.jpeg"):
            html = MODULE.build_index_page(records_by_pref, photos)
        self.assertIn('src="/manhole/image/1_lid.jpeg"', html)
        self.assertNotIn('1_latest.jpeg', html)

    def test_gallery_shows_more_than_eight_photos(self) -> None:
        """実機フィードバック: 8枚に絞らず、実在する写真は全部出す。"""
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["三重県"] = [
            {"id": str(i), "city": f"市{i}"} for i in range(12)
        ]
        photos = {str(i): {"created_at": "2026-01-01T00:00:00Z"} for i in range(12)}
        with mock.patch.object(MODULE, "_photo_asset_url", return_value="/x.jpeg"):
            html = MODULE.build_index_page(records_by_pref, photos)
        self.assertEqual(12, html.count('class="prefecture-card-photo"'))

    def test_gallery_falls_back_to_placeholder_when_nothing_is_installed_yet(self) -> None:
        """記録はあっても全て installed:false（設置予定）だけの都道府県は、
        カード自体は出す（0枚ではない＝非表示にはならない）が、ギャラリーは
        「まだ投稿写真がありません」になる。"""
        records_by_pref = dict(self.records_by_pref)
        records_by_pref["三重県"] = [{"id": "1", "installed": False}]
        html = MODULE.build_index_page(records_by_pref)
        self.assertIn('data-destination="mie"', html)
        self.assertIn(
            '<p class="prefecture-card-photo-empty">まだ投稿写真がありません</p>', html
        )

    def test_unphotographed_records_are_appended_after_photographed_ones(self) -> None:
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["三重県"] = [
            {"id": "1", "city": "津市"},
            {"id": "2", "city": "四日市市"},
        ]
        photos = {"1": {"created_at": "2026-01-01T00:00:00Z"}}
        with mock.patch.object(MODULE, "_photo_asset_url", return_value="/x.jpeg"):
            html = MODULE.build_index_page(records_by_pref, photos)
        photographed_pos = html.index('href="/manholes/1/"')
        placeholder_pos = html.index('href="/manholes/2/"')
        self.assertLess(photographed_pos, placeholder_pos)
        self.assertIn(
            '<a class="prefecture-card-photo prefecture-card-photo-needed" '
            'href="/manholes/2/" aria-label="四日市市のポケふた（写真募集中）の詳細を開く">'
            '<span class="prefecture-card-photo-placeholder" aria-hidden="true">写真募集中</span>',
            html,
        )

    def test_caption_uses_the_normalized_place_label_not_the_bare_city(self) -> None:
        """同一自治体に複数枚あるレコードは市町村名だけだと区別できない
        （例: 指宿市9枚）。display_names.attach_place_labels() が付ける
        place_label をキャプションに使う。"""
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["三重県"] = [
            {"id": "1", "city": "津市", "place_label": "津市 偕楽公園"},
        ]
        photos = {"1": {"created_at": "2026-01-01T00:00:00Z"}}
        with mock.patch.object(MODULE, "_photo_asset_url", return_value="/x.jpeg"):
            html = MODULE.build_index_page(records_by_pref, photos)
        self.assertIn(
            '<span class="prefecture-card-photo-city" aria-hidden="true">津市 偕楽公園</span>',
            html,
        )
        self.assertNotIn('>津市</span>', html)

    def test_caption_uses_the_canonical_title_when_place_label_is_absent(self) -> None:
        """place_label が無いレコードも地図と同じ title を使う。"""
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["三重県"] = [
            {"id": "1", "city": "四日市市", "title": "三重県/四日市市"},
        ]
        photos = {"1": {"created_at": "2026-01-01T00:00:00Z"}}
        with mock.patch.object(MODULE, "_photo_asset_url", return_value="/x.jpeg"):
            html = MODULE.build_index_page(records_by_pref, photos)
        self.assertIn(
            '<span class="prefecture-card-photo-city" aria-hidden="true">三重県/四日市市</span>',
            html,
        )

    def test_caption_adds_pokemon_name_when_place_label_is_still_ambiguous(self) -> None:
        """place_ambiguous のレコードは place_label だけでは区別が付かない
        ので、ポケモン名を添える（display_names.pokemon_suffix() と同じ規約）。"""
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["三重県"] = [
            {
                "id": "1",
                "city": "四日市市",
                "place_label": "四日市市",
                "place_ambiguous": True,
                "pokemons": ["フシギダネ"],
            },
        ]
        photos = {"1": {"created_at": "2026-01-01T00:00:00Z"}}
        with mock.patch.object(MODULE, "_photo_asset_url", return_value="/x.jpeg"):
            html = MODULE.build_index_page(records_by_pref, photos)
        self.assertIn(
            '<span class="prefecture-card-photo-city" aria-hidden="true">'
            '四日市市（フシギダネ）</span>',
            html,
        )

    def test_preinstall_record_never_shows_as_a_real_thumbnail(self) -> None:
        """installed:false（未設置）のレコードに写真データが残っていても、
        設置済みのポケふたと見分けがつかない形で出してはいけない。
        record id 461（福島県/小野）は installed:false のまま写真が
        ダウンロード済みという実データの不整合があり、これを再現する。"""
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["三重県"] = [
            {"id": "1", "city": "津市", "installed": False}
        ]
        photos = {"1": {"created_at": "2026-01-01T00:00:00Z"}}
        with mock.patch.object(MODULE, "_photo_asset_url", return_value="/manhole/image/1_latest.jpeg"):
            html = MODULE.build_index_page(records_by_pref, photos)
        self.assertNotIn('href="/manholes/1/"', html)
        self.assertIn(
            '<p class="prefecture-card-photo-empty">まだ投稿写真がありません</p>', html
        )

    def test_index_page_has_breadcrumb_json_ld(self) -> None:
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        html = MODULE.build_index_page(records_by_pref, {})
        ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))
        self.assertEqual(ld["@type"], "CollectionPage")
        self.assertEqual(
            [i["name"] for i in ld["breadcrumb"]["itemListElement"]], ["ポケふた図鑑", "都道府県から探す"]
        )
        self.assertIn('<a href="/">ポケふた図鑑</a>', html)

    def test_preinstall_only_recent_record_does_not_trigger_the_new_badge(self) -> None:
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["三重県"] = [
            {
                "id": "1",
                "installed": False,
                "first_seen": datetime.now(MODULE.JST).isoformat(),
            }
        ]
        html = MODULE.build_index_page(records_by_pref)
        self.assertNotIn('<span class="prefecture-new-badge">', html)

    def test_canonical_and_seo_meta(self) -> None:
        html = MODULE.build_index_page(self.records_by_pref)
        self.assertIn('<link rel="canonical" href="https://data.pokefuta.com/prefectures/">', html)
        self.assertIn('<meta name="robots" content="index,follow,max-image-preview:large">', html)
        self.assertIn("<title>47都道府県のご当地ポケモン一覧｜推しポケモンとポケふた｜ポケふた図鑑</title>", html)

    def test_local_pokemon_table_lists_all_47_prefectures(self) -> None:
        """「47都道府県 ご当地ポケモン」で来た人に答える表。ポケふたの無い県も
        行を残し、推しポケモンは公式の出典があるものだけ出す。"""
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["宮城県"] = [
            {"id": "1", "pokemons": ["ラプラス"]},
            {"id": "2", "pokemons": ["ラプラス", "ピカチュウ"]},
        ]
        oshi = {"宮城県": {"prefecture": "宮城県", "pokemon": ["ラプラス"], "role": "みやぎ応援ポケモン",
                           "source_url": "https://local.pokemon.jp/municipality/miyagi/"}}
        html = MODULE.build_index_page(records_by_pref, pokemon_slugs={"ラプラス": "lapras"}, oshi=oshi)
        table = re.search(r'<table class="local-pokemon-table">(.*?)</table>', html, re.S).group(1)
        self.assertEqual(table.count("<tr>") - 1, 47)
        row = re.search(r"<tr><th scope=\"row\"><a href=\"/prefectures/miyagi/\".*?</tr>", table).group(0)
        self.assertIn('<a href="/pokemon/lapras/"', row)
        self.assertIn("みやぎ応援ポケモン", row)
        self.assertIn("ピカチュウ", row)
        self.assertIn("2枚", row)
        hiroshima = re.search(r"<tr><th scope=\"row\"><a href=\"/prefectures/hiroshima/\".*?</tr>", table).group(0)
        self.assertIn("ポケふたは未設置", hiroshima)
        self.assertIn("（ポケモンローカルActs）がいるのは1道県", html)

    def test_local_pokemon_row_truncates_long_lists(self) -> None:
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["福島県"] = [{"id": str(i), "pokemons": [f"ポケモン{i}"]} for i in range(9)]
        html = MODULE.build_index_page(records_by_pref)
        self.assertIn('<a class="local-pokemon-more" href="/prefectures/fukushima/">ほか3匹</a>', html)

    def test_local_pokemon_count_includes_provisional_lids_like_the_card(self) -> None:
        """仮番号の蓋しかない県で、ポケモンが載るのに「0枚」にならないこと。"""
        records_by_pref = {name: [] for name in MODULE.PREFECTURE_ORDER}
        records_by_pref["群馬県"] = [{"id": "9001", "provisional": True, "pokemons": ["ロコン"]}]
        html = MODULE.build_index_page(records_by_pref)
        row = re.search(r"<tr><th scope=\"row\"><a href=\"/prefectures/gunma/\".*?</tr>", html).group(0)
        self.assertIn('<td class="local-pokemon-count">1枚</td>', row)
        self.assertIn('<span class="count-badge">1枚</span>', html)

    def test_load_oshi_rejects_entries_without_a_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "oshi.json"
            path.write_text(json.dumps([{"prefecture": "宮城県", "pokemon": ["ラプラス"], "role": "x"}]), encoding="utf-8")
            with self.assertRaises(ValueError):
                MODULE.load_oshi(path)

    def test_bundled_oshi_dataset_loads(self) -> None:
        oshi = MODULE.load_oshi(MODULE.DEFAULT_OSHI)
        self.assertEqual(len(oshi), 12)
        self.assertEqual(oshi["香川県"]["pokemon"], ["ヤドン"])

    def test_ga4_is_wired_up_via_the_shared_loader(self) -> None:
        """このページには実装当初 analytics.js の読み込みが漏れていて、
        カード/詳細リンク/キャンペーンバッジの data-track がどれも
        計測されない状態だった。build_page()（都道府県詳細ページ）と
        同じ規約で配線されていることを固定する。"""
        html = MODULE.build_index_page(self.records_by_pref)
        self.assertRegex(html, r'<script src="/assets/analytics\.js\?v=[^"]+"></script>')
        self.assertIn("window.PokefutaAnalytics.init({", html)
        self.assertIn("page_path: '/prefectures/'", html)
        self.assertIn("page_type: 'prefecture_index'", html)
        self.assertIn("window.PokefutaAnalytics.bindClickTracking({", html)
        self.assertNotIn("googletagmanager.com/gtag", html)

    def test_adsense_marker_is_present_for_the_prefecture_ad_slot(self) -> None:
        """都道府県詳細ページ（build_page()）と同じ "prefecture" 広告枠を
        一覧ページにも配置する。マーカーが無いと inject_adsense.py は
        検証用metaタグだけ入れて広告ユニットを一切出さない。"""
        html = MODULE.build_index_page(self.records_by_pref)
        self.assertIn("<!-- adsense:prefecture -->", html)

    def test_every_card_has_an_explicit_detail_link(self) -> None:
        """実機フィードバック: カード全体クリックだけでなく、
        「◯◯県の詳細を見る」という明示的なリンクが欲しい。"""
        html = MODULE.build_index_page(self.records_by_pref)
        self.assertIn(
            '<a class="prefecture-card-detail-link" href="/prefectures/mie/" '
            'data-track="prefectures_index_detail_click" data-destination="mie">'
            '三重県の詳細を見る →</a>',
            html,
        )

    def test_shows_an_active_campaign_badge(self) -> None:
        events = {
            "三重県": [
                {
                    "title": "テストスタンプラリー",
                    "url": "https://example.com/campaign",
                    "start": date(2026, 1, 1),
                    "end": date(2099, 1, 1),
                }
            ]
        }
        html = MODULE.build_index_page(self.records_by_pref, events=events)
        self.assertIn(
            '<a class="prefecture-card-campaign" href="https://example.com/campaign" '
            'target="_blank" rel="noopener noreferrer" '
            'data-track="prefectures_index_campaign_click">'
            '🎫 開催中: テストスタンプラリー</a>',
            html,
        )

    def test_shows_upcoming_not_active_for_a_not_yet_started_campaign(self) -> None:
        """end>=today だけで判定すると、開始前のイベントも「開催中」に
        なってしまう（_events_html() と同じ start ベースの出し分けが必要）。"""
        events = {
            "三重県": [
                {
                    "title": "まだ始まっていないイベント",
                    "url": "https://example.com/upcoming",
                    "start": date(2099, 1, 1),
                    "end": date(2099, 6, 1),
                }
            ]
        }
        html = MODULE.build_index_page(self.records_by_pref, events=events)
        self.assertIn("🎫 まもなく開催: まだ始まっていないイベント", html)
        self.assertNotIn("🎫 開催中: まだ始まっていないイベント", html)

    def test_omits_the_campaign_badge_once_the_event_has_ended(self) -> None:
        events = {
            "三重県": [
                {
                    "title": "終わったイベント",
                    "url": "https://example.com/ended",
                    "start": date(2020, 1, 1),
                    "end": date(2020, 2, 1),
                }
            ]
        }
        html = MODULE.build_index_page(self.records_by_pref, events=events)
        self.assertNotIn("終わったイベント", html)

    def test_omits_the_campaign_badge_without_event_data(self) -> None:
        html = MODULE.build_index_page(self.records_by_pref)
        self.assertNotIn('<a class="prefecture-card-campaign"', html)

    def test_carries_the_same_prefecture_trivia_summary_shows(self) -> None:
        """/summary/ の都道府県トリビアと同じデータ・同じ文言を出すこと。
        dataset/prefecture_trivia.json の北海道エントリそのものを使う
        （coverage_percent 100% の vulpix-family = 「ロコン系」がラベルになる）。"""
        trivia = {
            "北海道": {
                "trivia": [
                    {
                        "id": "hokkaido-support-vulpix",
                        "text": "北海道の推しポケモンは、雪景色にもなじむアローラロコンとロコンです",
                    },
                    {
                        "id": "北海道-vulpix-family-100",
                        "text": "県内50枚すべてにロコン系が登場します",
                    },
                ],
                "pokemon_coverage": [
                    {"label": "ロコン系", "pokemon": ["ロコン", "アローラロコン"], "cover_count": 50, "coverage_percent": 100.0},
                    {"label": "アローラロコン", "pokemon": ["アローラロコン"], "cover_count": 37, "coverage_percent": 74.0},
                ],
            }
        }
        html = MODULE.build_index_page(self.records_by_pref, trivia=trivia)
        self.assertIn(
            '<span class="prefecture-card-trivia-label">都道府県トリビア</span>ロコン系',
            html,
        )
        self.assertIn(
            "<li>北海道の推しポケモンは、雪景色にもなじむアローラロコンとロコンです</li>",
            html,
        )
        self.assertIn("<li>県内50枚すべてにロコン系が登場します</li>", html)

    def test_omits_the_trivia_block_when_no_trivia_data_exists(self) -> None:
        html = MODULE.build_index_page(self.records_by_pref, trivia={})
        self.assertNotIn('<div class="prefecture-card-trivia">', html)

    def test_omits_the_pokemon_label_when_no_100_percent_coverage_entry_exists(self) -> None:
        trivia = {
            "三重県": {
                "trivia": [{"id": "x", "text": "テストトリビア文"}],
                "pokemon_coverage": [
                    {"label": "何か", "pokemon": ["何か"], "cover_count": 1, "coverage_percent": 50.0}
                ],
            }
        }
        html = MODULE.build_index_page(self.records_by_pref, trivia=trivia)
        self.assertIn("<li>テストトリビア文</li>", html)
        self.assertNotIn('<span class="prefecture-card-trivia-label">', html)

    def test_shows_the_pokemon_badge_even_when_trivia_facts_list_is_empty(self) -> None:
        """/code-review 指摘: trivia が空の都道府県でも100%カバレッジの
        バッジは summary 側と同じく出す（summary の _build_prefecture_info_section
        は facts の有無とバッジを独立に判定しており、以前はここだけ
        trivia_list が空だとバッジごと握りつぶしていた）。"""
        trivia = {
            "三重県": {
                "trivia": [],
                "pokemon_coverage": [
                    {"label": "ロコン系", "pokemon": ["ロコン", "アローラロコン"], "cover_count": 50, "coverage_percent": 100.0},
                ],
            }
        }
        html = MODULE.build_index_page(self.records_by_pref, trivia=trivia)
        self.assertIn(
            '<span class="prefecture-card-trivia-label">都道府県トリビア</span>ロコン系',
            html,
        )
        self.assertNotIn('<ul class="prefecture-card-trivia-facts">', html)



class TriviaMunicipalityLinkTest(unittest.TestCase):
    """一覧カードのトリビア文の自治体名から市区町村ページへリンクする。"""

    RECORDS = [
        {"prefecture": "福岡県", "city": "北九州", "address": "福岡県北九州市門司区西海岸1丁目"},
        {"prefecture": "福岡県", "city": "太宰府", "address": "福岡県太宰府市宰府4丁目"},
        {"prefecture": "福岡県", "city": "福岡", "address": "福岡県福岡市博多区"},
    ]
    PATHS = {"北九州市": "/municipalities/fukuoka/kitakyushu/", "太宰府市": "/municipalities/fukuoka/dazaifu/"}

    def _facts(self, entries: list[dict]) -> str:
        links = MODULE._trivia_municipality_links(self.RECORDS, self.PATHS)
        return MODULE._index_card_trivia_html({"trivia": entries}, links)

    def test_city_names_link_to_municipality_pages(self) -> None:
        html = self._facts([{"type": "municipality_concentration",
                             "text": "最多は北九州の5枚で、次いで太宰府の3枚です"}])
        self.assertIn('<li>最多は<a href="/municipalities/fukuoka/kitakyushu/" '
                      'data-track="prefecture_municipality_click" data-surface="prefectures_index_trivia" '
                      'data-destination="/municipalities/fukuoka/kitakyushu/">北九州</a>の5枚で、次いで', html)
        self.assertIn('data-destination="/municipalities/fukuoka/dazaifu/">太宰府</a>の3枚です</li>', html)

    def test_city_without_page_stays_plain_text(self) -> None:
        html = self._facts([{"type": "municipality_concentration",
                             "text": "最多は北九州の5枚で、次いで福岡の2枚です"}])
        self.assertIn("次いで福岡の2枚です", html)
        self.assertEqual(1, html.count("<a "))

    def test_other_trivia_types_are_not_linked(self) -> None:
        # 自治体の話をしていない文に同じ文字列が出てもリンクしない
        html = self._facts([{"type": "pokemon_coverage", "text": "北九州の港にちなんだポケモンが描かれています"}])
        self.assertNotIn("<a ", html)

    def test_text_is_still_escaped(self) -> None:
        html = self._facts([{"type": "single_municipality", "text": "県内<2>枚のポケふたはすべて太宰府にあります"}])
        self.assertIn("県内&lt;2&gt;枚", html)
        self.assertIn('data-destination="/municipalities/fukuoka/dazaifu/">太宰府</a>', html)


class DesignManholeSectionTest(unittest.TestCase):
    """県ページから写真館に投稿されたデザインマンホールへ送る節。"""

    ROWS = [
        {"id": "pokefuta-design:a", "source_id": "a", "status": "active", "prefecture": "愛知県", "city": "名古屋市　北区",
         "title": "鯱<b>", "photo_url": "https://pokefuta.com/api/design-manholes/a/photo?size=small",
         "source_url": "https://pokefuta.com/design-manholes/a", "created_at": "2026-07-10T00:00:00Z"},
        {"id": "pokefuta-design:b", "source_id": "b", "status": "active", "prefecture": "愛知県", "city": "",
         "title": "", "photo_url": "https://pokefuta.com/api/design-manholes/b/photo?size=large",
         "source_url": "https://pokefuta.com/design-manholes/b", "created_at": "2026-09-01T00:00:00Z"},
        {"id": "pokefuta-design:c", "source_id": "c", "status": "hidden", "prefecture": "愛知県",
         "photo_url": "https://pokefuta.com/api/design-manholes/c/photo?size=small",
         "source_url": "https://pokefuta.com/design-manholes/c", "created_at": "2026-09-02T00:00:00Z"},
        {"id": "pokefuta-design:d", "source_id": "d", "status": "active", "prefecture": "愛知県",
         "photo_url": "https://evil.example/photo.jpg",
         "source_url": "https://pokefuta.com/design-manholes/d", "created_at": "2026-09-03T00:00:00Z"},
        {"id": "pokefuta-design:e", "source_id": "e", "status": "active", "prefecture": "愛知県",
         "photo_url": "https://pokefuta.com/api/design-manholes/e/photo?size=small",
         "source_url": "javascript:alert(1)", "created_at": "2026-09-04T00:00:00Z"},
    ]

    def setUp(self) -> None:
        import json
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "design.ndjson"
            path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in self.ROWS), encoding="utf-8")
            self.posts = MODULE.load_design_posts(path)

    def test_loads_only_active_posts_with_studio_urls_newest_first(self) -> None:
        self.assertEqual(["b", "a"], [post["id"] for post in self.posts["愛知県"]])

    def test_photos_are_forced_to_the_small_size(self) -> None:
        self.assertTrue(all(post["photo_url"].endswith("?size=small") for post in self.posts["愛知県"]))

    def test_section_links_each_post_to_the_studio_and_escapes_titles(self) -> None:
        html = MODULE._design_manhole_section("愛知県", "aichi", self.posts["愛知県"])
        self.assertIn("愛知県で見つかったデザインマンホール</h2>", html)
        # 写真館への他のリンクと同じく、図鑑のどの県から来たかを渡す
        self.assertIn('href="https://pokefuta.com/design-manholes/a?from=data&amp;pref=aichi"', html)
        self.assertIn('href="https://pokefuta.com/design-manholes?from=data&amp;pref=aichi"', html)
        self.assertIn("<strong>鯱&lt;b&gt;</strong><small>名古屋市北区</small>", html)
        # タイトルの無い投稿は「デザインマンホール」、市町村の無い投稿は県名で出す
        self.assertIn("<strong>デザインマンホール</strong><small>愛知県</small>", html)
        self.assertEqual(2, html.count('loading="lazy"'))
        self.assertNotIn("evil.example", html)
        self.assertNotIn("javascript:", html)

    def test_campaign_params_keep_existing_query_and_fragment(self) -> None:
        self.assertEqual("https://pokefuta.com/x?a=1&from=data&pref=aichi#top",
                         MODULE._with_campaign("https://pokefuta.com/x?a=1#top", "aichi"))

    def test_section_is_omitted_without_posts_and_caps_the_count(self) -> None:
        self.assertEqual("", MODULE._design_manhole_section("愛知県", "aichi", []))
        many = [dict(self.posts["愛知県"][0], id=str(i)) for i in range(MODULE.DESIGN_SHOWCASE_LIMIT + 3)]
        html = MODULE._design_manhole_section("愛知県", "aichi", many)
        self.assertEqual(MODULE.DESIGN_SHOWCASE_LIMIT, html.count('class="photo-card"'))
        self.assertIn(f"{MODULE.DESIGN_SHOWCASE_LIMIT + 3}枚のうち新しい{MODULE.DESIGN_SHOWCASE_LIMIT}枚", html)

    GROUPS = {
        "gundam": {"slug": "gundam", "label": "ガンダム"},
        "baseball": {"slug": "baseball", "label": "野球"},
        "carp": {"slug": "carp", "label": "カープ", "parent": "baseball"},
    }

    def test_posts_carry_tags_and_section_links_tags_to_studio_tag_pages(self) -> None:
        import json
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "design.ndjson"
            path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in self.ROWS), encoding="utf-8")
            posts = MODULE.load_design_posts(path, {"a": ["gundam"], "b": ["carp", "baseball", "unknown"]})["愛知県"]
        self.assertEqual({"b": ["carp", "baseball", "unknown"], "a": ["gundam"]},
                         {post["id"]: post["tags"] for post in posts})
        html = MODULE._design_manhole_section("愛知県", "aichi", posts, self.GROUPS)
        # 県内のタグ一覧（多い順・台帳に無いタグは出さない）
        row = html[html.index('class="design-tag-row"'):html.index("</nav>")]
        self.assertIn('href="https://pokefuta.com/design-manholes/tags/gundam?from=data&amp;pref=aichi"', row)
        self.assertIn("ガンダム<small>1</small>", row)
        self.assertIn("野球<small>1</small>", row)
        self.assertNotIn("unknown", html)
        # カードでは子のタグ（カープ）があれば親（野球）を省く
        self.assertIn('class="design-card-tag" href="https://pokefuta.com/design-manholes/tags/carp?', html)
        self.assertNotIn('class="design-card-tag" href="https://pokefuta.com/design-manholes/tags/baseball?', html)
        # タグが無ければ一覧もチップも出さない
        plain = MODULE._design_manhole_section("愛知県", "aichi", self.posts["愛知県"], self.GROUPS)
        self.assertNotIn("design-tag-row", plain)
        self.assertNotIn('class="design-card-tag"', plain)

    def test_design_tags_follow_canonical_ref_and_manual_tags(self) -> None:
        """写真館と同じ付け方。日次で入れ替わる実データの投稿IDには頼らず、合成データで確かめる。"""
        import json
        groups = [
            {"slug": "black-jack", "label": "ブラック・ジャック", "name": "ブラック・ジャック",
             "category": "anime", "kind": "catalog", "works": ["ブラック・ジャック"]},
            {"slug": "baseball", "label": "野球", "name": "野球のマンホール", "category": "sports", "kind": "open"},
            {"slug": "carp", "label": "カープ", "name": "広島東洋カープ", "category": "sports", "kind": "open",
             "parent": "baseball"},
        ]
        character = {"id": "bj-1", "work": "ブラック・ジャック", "status": "active", "prefecture": "東京都",
                     "lat": 35.75, "lng": 139.52}
        posts = [
            {"source_id": "linked", "status": "active", "canonical_ref": "character:bj-1"},
            {"source_id": "manual", "status": "active", "tags": ["carp", "unknown"]},
            {"source_id": "hidden", "status": "hidden", "tags": ["carp"]},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "groups.json").write_text(json.dumps(groups, ensure_ascii=False), encoding="utf-8")
            (root / "character.ndjson").write_text(json.dumps(character, ensure_ascii=False), encoding="utf-8")
            (root / "gundam.ndjson").write_text("", encoding="utf-8")
            (root / "design.ndjson").write_text("\n".join(json.dumps(p) for p in posts), encoding="utf-8")
            tags_by_post, by_slug = MODULE.load_design_tags(
                root / "design.ndjson", root / "character.ndjson", root / "gundam.ndjson", root / "groups.json")
        self.assertEqual({"linked": ["black-jack"], "manual": ["carp", "baseball"]}, tags_by_post)
        self.assertEqual({"black-jack", "baseball", "carp"}, set(by_slug))

    def test_page_shows_the_section_with_and_without_pokefuta(self) -> None:
        records = MODULE.load_records(MODULE.DEFAULT_MANHOLES)
        slugs = MODULE.load_pokemon_slugs(MODULE.DEFAULT_POKEMON)
        aichi = [r for r in records if r.get("prefecture") == "愛知県"]
        html = MODULE.build_page("愛知県", "aichi", aichi, 1, slugs, None, all_records=records,
                                 design_posts=self.posts["愛知県"])
        self.assertIn('id="design-manholes"', html)
        self.assertLess(html.index('id="pokemon-heading"'), html.index('id="design-heading"'))
        # ポケふたが無い県でも、投稿があれば出す
        empty = MODULE.build_page("広島県", "hiroshima", [], None, slugs, None, all_records=records,
                                  design_posts=[dict(self.posts["愛知県"][0])])
        self.assertIn("広島県で見つかったデザインマンホール</h2>", empty)
        none = MODULE.build_page("愛知県", "aichi", aichi, 1, slugs, None, all_records=records)
        self.assertNotIn('id="design-manholes"', none)


if __name__ == "__main__":
    unittest.main()
