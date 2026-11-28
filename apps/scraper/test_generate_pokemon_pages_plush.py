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
    generate_html,
    load_plush_links,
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


if __name__ == "__main__":
    unittest.main()
