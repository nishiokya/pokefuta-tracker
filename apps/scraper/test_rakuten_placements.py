"""楽天トラベルの枠を、県ページ（PC のカード）・地図の吹き出しに置いた位置と形を見る（蓋の詳細は外した）。"""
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

    # 県ページの文字の楽天トラベルの枠は 2026-12 に外した（6日で CTR 0.03%、すぐ下の AdSense の
    # クリック率も戻らなかったため）。2026-12-20 から PC だけの写真つきカードを、AdSense から離して
    # トリビアとマンホール一覧のあいだに置く。スマホには出さない
    def test_no_text_block_and_pc_card_away_from_adsense(self) -> None:
        self.assertNotIn('class="rakuten-affiliate"', self.html)
        self.assertNotIn(".rakuten-affiliate {", self.html)
        card = self.html.index('<aside class="rakuten-card"')
        self.assertLess(self.html.index('id="trivia-heading"'), card)
        self.assertLess(card, self.html.index('id="manhole-heading"'))
        self.assertLess(self.html.index("<!-- adsense:prefecture -->"), self.html.index('id="trivia-heading"'))
        self.assertIn('data-surface="prefecture_card"', self.html)
        self.assertIn('data-track="prefecture_affiliate_click"', self.html)
        self.assertIn("福井県の宿を探す", self.html)
        self.assertIn("福井県のレンタカーを探す", self.html)
        self.assertIn(".rakuten-card { display: none; }", self.html)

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

    # 蓋の詳細の楽天トラベルの枠は 2026-12-20 に外した（11/28〜12/19 で 25,232 PV に 7 クリック、
    # CTR 0.03%。県ページを外したとき（#972）と同じ水準）。AdSense の枠は設置場所の直後のまま
    def test_no_rakuten_block(self) -> None:
        html = self._html()
        self.assertNotIn('class="rakuten-affiliate"', html)
        self.assertNotIn("manhole_affiliate_click", html)
        self.assertNotIn(".rakuten-affiliate {", html)
        self.assertLess(html.index("<section class='location-section"), html.index("<!-- adsense:manhole -->"))
        self.assertIn("PokefutaAnalytics.bindClickTracking(", html)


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
