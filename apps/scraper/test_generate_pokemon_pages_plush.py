"""ポケモンのページの「ぬいぐるみを楽天ブックスで探す」（広告）。dataset/pokemon_plush_links.json に載せたポケモンの日本語ページだけ。"""

import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from apps.scraper.generate_pokemon_pages import (
    LANG_CONFIGS,
    LP_STRINGS,
    PLUSH_LINKS_JSON,
    PLUSH_PHOTO_LIMIT,
    generate_html,
    load_plush_links,
    load_plush_photos,
    load_pokemon_metadata,
)

MANHOLES = [{"id": "42", "prefecture": "香川県", "city": "高松", "title": "香川県/高松", "pokemons": ["ヤドン"]}]
SLOWPOKE = {"slug": "slowpoke", "names": {"ja": "ヤドン", "en": "Slowpoke"}}


def _html(plush_query: str, lang: str = "ja") -> str:
    return generate_html(
        slug="slowpoke", pokemon=SLOWPOKE, manholes=MANHOLES, related=[], taxonomy_related={},
        image_dir=Path("/nonexistent"), lang=lang, lang_config=LANG_CONFIGS[lang], strings=LP_STRINGS[lang],
        translate_pref=lambda pref: pref, plush_query=plush_query,
    )


class PlushLinkTests(unittest.TestCase):
    def test_link_goes_to_rakuten_books_search_through_affiliate(self):
        html = _html("ポケモン ヤドン ぬいぐるみ")
        self.assertIn("広告・楽天ブックス", html)
        self.assertIn("ヤドンのぬいぐるみを探す", html)
        self.assertIn('rel="nofollow sponsored noopener"', html)
        href = html.split('class="rakuten-affiliate-links"><a href="', 1)[1].split('"', 1)[0].replace("&amp;", "&")
        self.assertTrue(href.startswith("https://hb.afl.rakuten.co.jp/hgc/"))
        target = unquote(parse_qs(urlparse(href).query)["pc"][0])
        self.assertTrue(target.startswith("https://books.rakuten.co.jp/search?sitem="))
        self.assertEqual(parse_qs(urlparse(target).query)["sitem"][0], "ポケモン ヤドン ぬいぐるみ")
        self.assertIn("trackEvent('pokemon_affiliate_click', {surface: 'pokemon_lp'", html)
        # リンクの枠の見た目（rakuten_affiliate.CSS）も一緒に入る
        self.assertIn(".rakuten-affiliate {", html)
        # ぬいぐるみの枠は宿・レンタカーより小さい文字（rakuten_affiliate.CSS の --plush）
        self.assertIn('class="rakuten-affiliate rakuten-affiliate--plush"', html)
        self.assertIn(".rakuten-affiliate--plush p {", html)

    def test_no_link_without_query_or_on_translated_pages(self):
        for html in (_html(""), _html("ポケモン ヤドン ぬいぐるみ", lang="en")):
            self.assertNotIn("rakuten-affiliate", html)
            self.assertNotIn("pokemon_affiliate_click", html)

    def test_query_is_escaped(self):
        html = _html('<b>"x"</b>')
        self.assertNotIn('<b>"x"</b>', html)


class PlushLinksDatasetTests(unittest.TestCase):
    def test_dataset_slugs_and_queries(self):
        links = load_plush_links()
        self.assertTrue(links, "dataset/pokemon_plush_links.json が空か読めない")
        for slug, query in links.items():
            with self.subTest(slug=slug):
                self.assertRegex(slug, r"^[a-z0-9-]+$")
                self.assertIn("ぬいぐるみ", query)

    def test_missing_or_broken_file_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            self.assertEqual(load_plush_links(path), {})
            path.write_text("{broken", encoding="utf-8")
            self.assertEqual(load_plush_links(path), {})
            path.write_text(json.dumps({"links": {"pikachu": " ", "eevee": "ポケモン イーブイ ぬいぐるみ"}}), encoding="utf-8")
            self.assertEqual(load_plush_links(path), {"eevee": "ポケモン イーブイ ぬいぐるみ"})
        self.assertTrue(PLUSH_LINKS_JSON.name.endswith(".json"))


LID = [0.1, 0.1, 0.5, 0.5]
TAGS = {"plush": True, "plush_box": [0.5, 0.5, 0.9, 0.9], "lid": LID, "crop": [0.0, 0.0, 0.75, 1.0]}


def _photo(photo_id, names, created="2026-11-01T00:00:00Z", manhole_id=42, src="model", tags=TAGS):
    return {
        "id": photo_id, "manhole_id": manhole_id, "created_at": created, "shot_at": created,
        "poster_name": "投稿者A", "poster_public_id": "pub-1",
        "ai_tags": {**tags, "plush_pokemon": names, "plush_pokemon_src": src},
    }


def _photos_html(photos, lang="ja", plush_query="") -> str:
    return generate_html(
        slug="slowpoke", pokemon=SLOWPOKE, manholes=MANHOLES, related=[], taxonomy_related={},
        image_dir=Path("/nonexistent"), lang=lang, lang_config=LANG_CONFIGS[lang], strings=LP_STRINGS[lang],
        translate_pref=lambda pref: pref, plush_query=plush_query,
        plush_photos=photos, manholes_by_id={"42": MANHOLES[0]},
    )


class PlushPhotosSectionTests(unittest.TestCase):
    def test_no_photos_no_section(self):
        for lang in LANG_CONFIGS:
            html = _photos_html([], lang=lang)
            self.assertNotIn("plush-photos", html)
            self.assertNotIn("plush-photo-card", html)

    def test_section_in_every_language_with_heading_and_card(self):
        for lang in LANG_CONFIGS:
            with self.subTest(lang=lang):
                html = _photos_html([_photo("p1", ["ヤドン"])], lang=lang)
                self.assertIn("<section class='section-card plush-photos'>", html)
                self.assertEqual(html.count("plush-photo-card'"), 1)
                self.assertIn("https://pokefuta.com/api/photo/p1?size=small", html)
                self.assertIn("href='/manholes/42/'", html)
                self.assertIn("click_pokemon_plush_photo", html)
                self.assertIn('loading="lazy"', html)
                for part in LP_STRINGS[lang]["plush_photos_heading"].split("{name}"):
                    self.assertIn(part, html)
        self.assertIn("ヤドンのぬいぐるみと旅したポケふた", _photos_html([_photo("p1", ["ヤドン"])]))
        self.assertIn("Poké Lids visited with a Slowpoke plush", _photos_html([_photo("p1", ["ヤドン"])], lang="en"))

    def test_human_and_model_both_shown_and_no_poster_leak(self):
        html = _photos_html([_photo("a", ["ヤドン"], src="human"), _photo("b", ["ヤドン"], src="model")])
        self.assertEqual(html.count("plush-photo-card'"), 2)
        for leak in ("投稿者A", "pub-1", "plush_pokemon_src"):
            self.assertNotIn(leak, html)

    def test_caps_at_limit_and_links_to_gallery(self):
        photos = [_photo(f"p{i:02d}", ["ヤドン"], created=f"2026-11-{i + 1:02d}T00:00:00Z") for i in range(PLUSH_PHOTO_LIMIT + 3)]
        html = _photos_html(photos)
        self.assertEqual(html.count("plush-photo-card'"), PLUSH_PHOTO_LIMIT)
        self.assertIn("href='/gallery/plush/'", html)
        self.assertNotIn("click_pokemon_plush_more", _photos_html(photos[:PLUSH_PHOTO_LIMIT]))

    def test_hero_card_has_newest_plush_photo_only(self):
        photos = [_photo("new", ["ヤドン"]), _photo("old", ["ヤドン"])]
        html = _photos_html(photos, plush_query="ポケモン ヤドン ぬいぐるみ")
        hero = html[html.index('<div class="poke-hero'):html.index('<div class="back-links">')]
        self.assertIn("<div class='poke-hero-plush'>", hero)
        self.assertIn("api/photo/new?size=small", hero)
        self.assertNotIn("api/photo/old", hero)
        self.assertIn("surface: 'pokemon_lp_hero'", hero)
        self.assertNotIn('<aside class="rakuten-affiliate rakuten-affiliate--plush"', hero)
        self.assertIn(".poke-hero-plush {", html)
        # 写真が無ければヒーローには何も足さない
        self.assertNotIn("poke-hero-plush", _photos_html([], plush_query="ポケモン ヤドン ぬいぐるみ"))

    def test_rakuten_link_is_inside_the_section(self):
        html = _photos_html([_photo("p1", ["ヤドン"])], plush_query="ポケモン ヤドン ぬいぐるみ")
        section = html[html.index("<section class='section-card plush-photos'>"):]
        section = section[:section.index("</section>")]
        self.assertIn('<aside class="rakuten-affiliate rakuten-affiliate--plush"', section)
        self.assertIn("ヤドンと一緒にポケふためぐりに", section)
        # 写真の一覧の下、「AI が見つけています」の注記の上
        self.assertLess(section.index("plush-photo-list"), section.index("rakuten-affiliate"))
        self.assertLess(section.index("rakuten-affiliate"), section.index("plush-photo-note"))
        self.assertEqual(html.count('<aside class="rakuten-affiliate rakuten-affiliate--plush"'), 1)
        # 段が無いページは今まで通りリンクだけ
        self.assertEqual(_photos_html([], plush_query="ポケモン ヤドン ぬいぐるみ").count('<aside class="rakuten-affiliate rakuten-affiliate--plush"'), 1)
        # 訳したページは写真の段だけ（広告なし）
        self.assertNotIn('<aside class="rakuten-affiliate rakuten-affiliate--plush"', _photos_html([_photo("p1", ["ヤドン"])], lang="en", plush_query="x"))

    def test_section_comes_before_related_pokemon(self):
        html = generate_html(
            slug="slowpoke", pokemon=SLOWPOKE, manholes=MANHOLES, related=[], taxonomy_related={},
            image_dir=Path("/nonexistent"), lang="ja", lang_config=LANG_CONFIGS["ja"], strings=LP_STRINGS["ja"],
            translate_pref=lambda pref: pref, plush_photos=[_photo("p1", ["ヤドン"])],
            manholes_by_id={"42": MANHOLES[0]},
        )
        # 関連ポケモンの段が無いときもページは作れる。あるときは写真の段がその上（related_html の位置をテンプレートで確かめる）
        import inspect
        from apps.scraper import generate_pokemon_pages as g
        src = inspect.getsource(g.generate_html)
        self.assertLess(src.index("{plush_photos_block}"), src.index("{related_html}"))
        self.assertIn("plush-photos'", html)

    def test_date_is_jst(self):
        # UTC 16:00 は日本では翌日。ギャラリー（format_date_jst）と同じ日付にする
        html = _photos_html([_photo("p1", ["ヤドン"], created="2026-11-28T16:00:00Z")])
        self.assertIn("<time datetime='2026-11-29'>2026-11-29</time>", html)
        self.assertNotIn("2026-11-28", html)

    def test_unknown_manhole_still_renders_without_link(self):
        html = _photos_html([_photo("p1", ["ヤドン"], manhole_id=9999)])
        self.assertIn("plush-photo-card'", html)
        self.assertNotIn("/manholes/9999/", html)


class LoadPlushPhotosTests(unittest.TestCase):
    META = [
        {"slug": "vulpix", "form": None, "names": {"ja": "ロコン"}},
        {"slug": "vulpix-alola", "form": "alola", "names": {"ja": "ロコン"}},
        {"slug": "pikachu", "form": None, "names": {"ja": "ピカチュウ"}},
        {"slug": "gombe", "form": None, "names": {"ja": "ゴンベ"}},
    ]

    def _load(self, photos):
        with tempfile.TemporaryDirectory() as tmp:
            meta = Path(tmp) / "m.json"
            meta.write_text(json.dumps(self.META, ensure_ascii=False), encoding="utf-8")
            tagged = Path(tmp) / "t.json"
            tagged.write_text(json.dumps({"plush_pokemon": {"photos": photos}}, ensure_ascii=False), encoding="utf-8")
            return load_plush_photos(tagged, load_pokemon_metadata(meta))

    def test_name_match_newest_first_and_multiple_pokemon(self):
        got = self._load([
            _photo("old", ["ピカチュウ"], created="2026-01-01T00:00:00Z"),
            _photo("new", ["ピカチュウ", "ゴンベ"], created="2026-02-01T00:00:00Z"),
            _photo("none", ["ミュウ"]),
        ])
        self.assertEqual([p["id"] for p in got["pikachu"]], ["new", "old"])
        self.assertEqual([p["id"] for p in got["gombe"]], ["new"])
        self.assertNotIn("mew", got)

    def test_form_photos_go_to_the_base_form_page_only(self):
        got = self._load([_photo("a", ["ロコン"])])
        self.assertEqual([p["id"] for p in got["vulpix"]], ["a"])
        self.assertNotIn("vulpix-alola", got)

    def test_hiragana_variant_matches(self):
        got = self._load([_photo("a", ["ゴンべ"])])
        self.assertEqual([p["id"] for p in got["gombe"]], ["a"])

    def test_bad_entries_and_missing_file_are_ignored(self):
        bad = _photo("x", ["ピカチュウ"], src="robot")
        got = self._load([bad, {"id": 3}, "junk", _photo("ok", ["ピカチュウ"])])
        self.assertEqual([p["id"] for p in got["pikachu"]], ["ok"])
        self.assertEqual(load_plush_photos(Path("/nonexistent.json"), {}), {})


class PlushStringsParityTests(unittest.TestCase):
    def test_every_language_has_the_plush_photo_strings(self):
        for lang, strings in LP_STRINGS.items():
            for key in ("plush_photos_heading", "plush_photos_more", "plush_photo_alt", "plush_photos_note"):
                self.assertTrue(strings.get(key), f"{lang}:{key}")


if __name__ == "__main__":
    unittest.main()
