"""英語版トップ（/en/index.html）の生成ブロックの検査。

データと写真の選び方は日本語版と共有しているので、ここでは英語の文言と
/en/ から見たリンク先（英語ページは ./、日本語のみのページと画像は ../）を見る。
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from apps.scraper import generate_top_page_en as module
from apps.scraper.prefectures import PREFECTURE_PAGE_LANGS
from apps.scraper.test_generate_top_page import SHELL, TODAY, Fixture, _block, _event, _records

ROOT = Path(__file__).resolve().parents[2]
INDEX_EN = ROOT / "apps" / "web" / "index.en.html"
# 英語版は日本語のテーマチップ（tag-chips）を持たず、themes ブロックを自前で描く。
# 「探し方」（ways）は日本語版から外したが英語版には残すので、ここで足す
EN_SHELL = re.sub(
    r"[ ]*<!-- tag-chips:start -->.*?<!-- tag-chips:end -->",
    "          <!-- home:themes:start -->\n          <!-- home:themes:end -->",
    SHELL,
    flags=re.DOTALL,
).replace(
    "    <!-- home:newrelease:start -->",
    "    <!-- home:ways:start -->\n    <!-- home:ways:end -->\n    <!-- home:newrelease:start -->",
    1,
)
JA_TEXT = re.compile(r"[぀-ヿ一-鿿]")


def _visible(html: str) -> str:
    """日本語が混ざってよい箇所（JSON-LD の正式名称・計測引数・lang="ja" のイベント名）を除く。"""
    html = re.sub(r"<script.*?</script>", "", html, flags=re.DOTALL)
    html = re.sub(r'onclick="[^"]*"', "", html)
    return re.sub(r'<b lang="ja">[^<]*</b>', "", html)


class EnglishTopTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.en = module.English(pokemon_metadata=None)
        self.en.pokemon_by_slug = {"pikachu": "Pikachu", "lapras": "Lapras"}
        self.en.pokemon = {"ピカチュウ": "Pikachu", "ラプラス": "Lapras"}

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def html(self, fixture: Fixture | None = None) -> str:
        fixture = fixture or Fixture(self.tmp)
        data = fixture.data()
        data.tag_counts = {"world_heritage": 50, "seaside": 40}
        return module.apply_blocks(EN_SHELL, data, self.en)

    def test_description_and_h1_use_real_counts_in_english(self) -> None:
        html = self.html()
        head = _block(html, "head")
        self.assertIn("Find all 20 Poké Lids", head)
        self.assertIn("across 10 prefectures in Japan", head)
        self.assertIn("Explore all 20 Poké Lids in Japan by map and list</h1>", html)

    def test_json_ld_points_at_the_english_page(self) -> None:
        ld = json.loads(re.search(r'ld\+json">(.*?)</script>', self.html(), re.DOTALL).group(1))
        graph = {node["@type"]: node for node in ld["@graph"]}
        self.assertEqual("https://data.pokefuta.com/en/", graph["CollectionPage"]["url"])
        self.assertEqual("en", graph["CollectionPage"]["inLanguage"])
        self.assertEqual(10, graph["ItemList"]["numberOfItems"])
        self.assertEqual("Poké Lids in Hokkaido (2)", graph["ItemList"]["itemListElement"][0]["name"])

    def test_ways_section_is_rendered_in_english(self) -> None:
        self.assertIn("<!-- home:ways:start -->", EN_SHELL)
        ways = _block(self.html(), "ways")
        self.assertIn('id="home-ways"', ways)
        self.assertIn("surface:'top_search_ways'", ways)

    def test_no_japanese_in_visible_text(self) -> None:
        events = [_event("東京都", "東京スタンプラリー", "2026-08-01", "2026-12-31")]
        html = self.html(Fixture(self.tmp, events=events))
        self.assertIn('<b lang="ja">東京スタンプラリー</b>', html)
        leftovers = JA_TEXT.findall(re.sub(r"<!--.*?-->", "", _visible(html), flags=re.DOTALL))
        self.assertEqual([], leftovers)

    def test_paths_from_the_en_directory(self) -> None:
        html = self.html()
        srcs = re.findall(r'<img [^>]*src="([^"]+)"', html)
        self.assertTrue(srcs)
        self.assertTrue(all(src.startswith("../") for src in srcs))
        self.assertRegex(html, r'href="\.\./manholes/\d+/"')
        # 英語は訳した県ページ（/en/prefectures/）へ。日本語版だけのイベントは日本語版へ
        self.assertIn('href="prefectures/hokkaido/"', html)
        self.assertNotIn('href="../prefectures/hokkaido/"', _block(html, "pref"))
        self.assertIn('href="pokemon/pikachu/"', html)
        self.assertIn('href="map.html?tag=', html)
        self.assertNotIn('href="/tags/', html)
        self.assertNotIn('href="manholes/', html)

    def test_new_release_media_is_shared_across_languages(self) -> None:
        records = _records()
        for record in records[:2]:
            record["added_at"] = "2026-09-20T00:00:00Z"
        data = Fixture(self.tmp, records=records, drop_photos=("2",)).data()
        for lang, label in (
            ("en", "Photo wanted"), ("zh-TW", "徵集照片"), ("zh-CN", "征集照片"), ("ko", "사진 모집 중")
        ):
            with self.subTest(lang=lang):
                html = module.render_newrelease(data, module.Locale(lang))
                self.assertIn('src="../manhole/image/1_latest.jpeg"', html)
                self.assertIn(f'<span class="home-newrel__status">{label}</span>', html)

    def test_prefectures_and_regions_are_in_english(self) -> None:
        block = _block(self.html(), "pref")
        self.assertIn("Hokkaido &amp; Tohoku", block)
        self.assertIn('<span class="home-pref__name">Hokkaido</span>', block)
        self.assertIn("As of September 2026, there are no Poké Lids in", block)
        self.assertIn(">Gunma</a>", block)
        self.assertNotIn("(Japanese)", block)
        self.assertNotIn('hreflang="ja"', block)
        self.assertIn('class="home-more" href="prefectures/"', block)

    def test_photos_are_lazy_outside_the_hero_and_dated_in_english(self) -> None:
        html = self.html()
        self.assertNotIn("<img", _block(html, "hero"))
        gallery = _block(html, "photos")
        self.assertEqual(module.ja.GALLERY_PHOTO_LIMIT, gallery.count('loading="lazy"'))
        self.assertRegex(gallery, r'<time datetime="2026-09-\d\d">Sep \d+</time>')
        self.assertIn("Fan photo of the Poké Lid in", gallery)

    def test_desktop_map_pins_are_labelled_in_english(self) -> None:
        hero = _block(self.html(), "hero")
        payload = json.loads(re.search(r'id="home-map-data">(.*?)</script>', hero).group(1))
        pins = {pin["prefecture"]: pin for pin in payload["pins"]}
        self.assertEqual(10, len(pins))
        self.assertEqual("Tokyo", pins["東京都"]["label"])
        self.assertEqual("Tokyo: 2 Poké Lids — view on the map", pins["東京都"]["title"])
        self.assertIn('<a class="home-map__cta" href="map.html"', hero)
        self.assertIn('home-quick__link--near" href="map.html?near=me"', hero)
        self.assertNotIn("現在地", hero)
        self.assertIn("Open the full-screen map", hero)
        self.assertNotIn("<picture>", hero)

    def test_themes_use_english_labels(self) -> None:
        block = _block(self.html(), "themes")
        self.assertIn("World Heritage", block)
        self.assertIn("click_hub_tag", block)

    def test_events_fold_after_three(self) -> None:
        events = [_event(p, f"E{i}", "2026-08-01", f"2026-12-{10 + i}") for i, p in enumerate(["北海道", "宮城県", "東京都", "京都府"])]
        block = _block(self.html(Fixture(self.tmp, events=events)), "events")
        self.assertIn("Show all (4)", block)
        self.assertIn(">Ongoing<", block)

    def test_same_events_as_the_japanese_top(self) -> None:
        def names(text: str) -> set[str]:
            return set(re.findall(r"trackEvent\(\s*'([a-z_]+)'", text))
        ja_html = (ROOT / "apps/web/index.html").read_text(encoding="utf-8")
        en_html = INDEX_EN.read_text(encoding="utf-8")
        # 日本語版の「目的から探す」の一覧リンク（ルート・テーマ）は件数入りで生成時に入るので静的HTMLには無い
        self.assertEqual(names(ja_html), names(en_html) - {"click_hub_tag_all"})

    def test_hero_quick_links_match_the_japanese_destinations(self) -> None:
        """英語の「近く」ページは無いので、PC の追加はテーマだけ（横いっぱい）。"""
        hero = _block(self.html(), "hero")
        nav = re.search(r'<nav class="home-quick".*?</nav>', hero, re.S).group(0)
        links = re.findall(r'<a class="home-quick__link ([^"]*)" href="([^"]+)" onclick="([^"]+)"', nav)
        got = {href: (cls.strip(), re.search(r"destination:'([^']+)'", js).group(1)) for cls, href, js in links}
        self.assertEqual({
            "map.html?near=me": ("home-quick__link--primary home-quick__link--near", "map_nearby"),
            "map.html": ("home-quick__link--map", "map"),
            "#home-pref": ("", "home_pref_section"),
            "pokemon/": ("", "pokemon_index"),
            "map.html?view=theme": ("home-quick__link--desktop home-quick__link--wide", "map_theme_directory"),
        }, got)
        self.assertNotIn("nearby.html", nav)

    def test_committed_page_has_every_marker(self) -> None:
        html = INDEX_EN.read_text(encoding="utf-8")
        for name in ["head", *module.RENDERERS]:
            with self.subTest(name=name):
                self.assertIn(f"<!-- home:{name}:start -->", html)
        self.assertIn('<html lang="en">', html)
        self.assertIn('<link rel="canonical" href="https://data.pokefuta.com/en/">', html)
        self.assertIn("../assets/top-home.css", html)
        self.assertIn('<script src="../assets/top-home-map.js?v=', html)
        self.assertNotRegex(html, r'<script[^>]+leaflet')



class LocalizedTopTest(unittest.TestCase):
    """zh-TW / zh-CN / ko のトップも英語版と同じ雛形・同じ構成で作る。"""

    LANGS = {"zh-TW": "寶可夢人孔蓋", "zh-CN": "宝可梦井盖", "ko": "포켓몬 맨홀"}

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_every_language_is_fully_translated(self) -> None:
        en_keys = set(module.TEXT["en"])
        for lang in self.LANGS:
            self.assertEqual(en_keys, set(module.TEXT[lang]), lang)
            self.assertEqual(set(module.TEXT["en"]["regions"]), set(module.TEXT[lang]["regions"]), lang)

    def test_shell_and_blocks_are_in_the_language(self) -> None:
        shell = INDEX_EN.read_text(encoding="utf-8")
        for lang, lid in self.LANGS.items():
            loc = module.Locale(lang, pokemon_metadata=None)
            page = module.localize_shell(shell, loc)
            self.assertIn(f'<html lang="{lang}">', page)
            self.assertIn(f'<link rel="canonical" href="https://data.pokefuta.com/{lang}/">', page)
            self.assertNotIn("Poké Lids Directory", page)
            self.assertNotIn(">Search by purpose<", page)
            data = Fixture(self.tmp, events=[_event("東京都", "東京スタンプラリー", "2026-08-01", "2026-12-31")]).data()
            html = module.apply_blocks(EN_SHELL, data, loc)
            self.assertIn(lid, _block(html, "hero"))
            # 訳した県ページがある言語はその言語の県ページへ、無い言語は日本語版へ
            expected = "prefectures/tokyo/" if lang in PREFECTURE_PAGE_LANGS else "../prefectures/tokyo/"
            self.assertIn(f'href="{expected}"', _block(html, "pref"))
            visible = _visible(html)
            for english in ("Poké Lids are", "Choose how to search", "Latest fan photos", "Show all", "All Pokémon"):
                self.assertNotIn(english, visible, f"{lang}: {english}")

    def test_shell_change_is_noticed(self) -> None:
        with self.assertRaises(ValueError):
            module.localize_shell("<html lang=\"en\"></html>", module.Locale("ko", pokemon_metadata=None))


if __name__ == "__main__":
    unittest.main()
