"""楽天トラベルの枠を、蓋の詳細・地図の吹き出しに置いた位置と形を見る（県ページは外した）。"""
from __future__ import annotations

import importlib.util
import re
import unittest
from pathlib import Path

from apps.scraper import rakuten_affiliate as RAKUTEN

HERE = Path(__file__).parent


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


PREF = _load("generate_prefecture_pages")
MANHOLE = _load("generate_manhole_pages")


class PrefecturePageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        records = PREF.load_records(PREF.DEFAULT_MANHOLES)
        cls.html = PREF.build_page(
            "福井県", "fukui", [r for r in records if r.get("prefecture") == "福井県"],
            PREF.build_rankings(records)["福井県"], PREF.load_pokemon_slugs(PREF.DEFAULT_POKEMON),
            PREF.load_trivia(PREF.DEFAULT_TRIVIA)["福井県"], photos=PREF.load_photos(PREF.DEFAULT_PHOTOS),
        )

    # 県ページの楽天トラベルの枠は 2026-12 に外した（6日で CTR 0.03%、すぐ下の AdSense の
    # クリック率も戻らなかったため）。AdSense の枠は #933 の前と同じ、回り方の案内の直後に戻す
    def test_no_rakuten_block(self) -> None:
        self.assertNotIn('class="rakuten-affiliate"', self.html)
        self.assertNotIn("prefecture_affiliate_click", self.html)
        self.assertNotIn(".rakuten-affiliate {", self.html)

    def test_adsense_slot_sits_after_the_map_and_before_the_photos(self) -> None:
        self.assertEqual(1, self.html.count("<!-- adsense:prefecture -->"))
        slot = self.html.index("<!-- adsense:prefecture -->")
        self.assertLess(self.html.index('id="map-heading"'), slot)
        self.assertLess(slot, self.html.index('id="manhole-heading"'))


class ManholePageTest(unittest.TestCase):
    def _html(self, **extra) -> str:
        manhole = {"id": "170", "prefecture": "宮崎県", "city": "門川町", "lat": 32.47, "lng": 131.65,
                   "pokemons": ["マケンカニ"], **extra}
        return MANHOLE.generate_html(
            manhole=manhole, photo=None, pokemon_meta={}, nearby=[], same_pref=[], pref_total=26,
            same_pokemon=[], id_to_image_url={}, city_total=1, same_pokemon_total=1,
        )

    def test_block_follows_the_location_and_is_tracked(self) -> None:
        html = self._html()
        block = html.index('class="rakuten-affiliate"')
        self.assertLess(html.index("<section class='location-section"), block)
        self.assertLess(block, html.index("<!-- adsense:manhole -->"))
        self.assertIn("門川町のポケふたに会いに行くなら", html)
        self.assertIn("宮崎県の宿を探す", html)
        self.assertIn("yado%2Fmiyazaki%2F", html)
        self.assertIn('data-track="manhole_affiliate_click"', html)
        self.assertIn("PokefutaAnalytics.bindClickTracking(", html)
        # 経路案内はヒーローの1つだけのまま
        self.assertEqual(1, html.count('class="visit-cta"'))

    def test_preinstall_manhole_has_no_block(self) -> None:
        self.assertNotIn('class="rakuten-affiliate"', self._html(installed=False))


class MapPopupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = (HERE.parent / "web" / "map.html").read_text(encoding="utf-8")

    def test_js_link_uses_the_same_affiliate_id_and_suffix(self) -> None:
        self.assertIn(f"const RAKUTEN_AFFILIATE_ID = '{RAKUTEN.AFFILIATE_ID}';", self.html)
        self.assertIn(f"const RAKUTEN_LINK_SUFFIX = '{RAKUTEN.LINK_SUFFIX}';", self.html)
        self.assertIn("/_RTLink159064?pc=${encodeURIComponent(url)}", self.html)

    def test_popup_line_is_a_text_link_after_the_actions(self) -> None:
        actions = self.html.index("${detailLink}")
        self.assertLess(actions, self.html.index("${rakutenLine}"))
        line = re.search(r"const rakutenLine = .*?: '';", self.html, re.S).group(0)
        self.assertIn('class="travel-popup-pr"', line)
        self.assertNotIn("travel-popup-action", line)
        self.assertIn("!isPreinstall", line)
        self.assertIn('rel="nofollow sponsored noopener"', line)
        self.assertIn("map_affiliate_click", line)
        self.assertIn(">PR<", line)


if __name__ == "__main__":
    unittest.main()
