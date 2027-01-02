"""KKday の広告リンクが、英語・繁体字のトップ・県・蓋の詳細に1本ずつだけ出ることを見る。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from apps.scraper import generate_manhole_pages_i18n as manhole
from apps.scraper import generate_prefecture_pages as pref_ja
from apps.scraper import generate_prefecture_pages_i18n as pref
from apps.scraper import generate_top_page_en as top
from apps.scraper import kkday_affiliate as kkday

ASIDE = '<aside class="kkday-affiliate"'


class KkdayLinkTest(unittest.TestCase):
    def test_link_has_cid_and_ad_attributes(self) -> None:
        html = kkday.block_html("zh-TW", event="e", surface="s", pref="香川縣")
        self.assertIn('href="https://www.kkday.com/zh-tw/product/productlist/%E9%A6%99%E5%B7%9D?cid=29581"', html)
        self.assertIn('rel="nofollow sponsored noopener"', html)
        self.assertIn("廣告・KKday", html)

    def test_short_pref(self) -> None:
        self.assertEqual(["東京", "京都", "北海道", "沖繩"],
                         [kkday.short_pref(n) for n in ("東京都", "京都府", "北海道", "沖繩縣")])

    def test_other_languages_are_empty(self) -> None:
        for lang in ("ja", "ko", "zh-CN"):
            self.assertEqual("", kkday.block_html(lang, event="e", surface="s"))


class KkdayPlacementTest(unittest.TestCase):
    def check(self, zh: str, en: str, event: str, surface: str) -> None:
        for page, locale, disclosure, experiment in (
            (zh, "zh-tw", "廣告・KKday", "kkday-01"), (en, "en", "Ad · KKday", "kkday-en-01")
        ):
            self.assertEqual(1, page.count(ASIDE))
            self.assertIn(f"trackEvent('{event}',{{surface:'{surface}',destination:'kkday'}})", page)
            self.assertIn(".kkday-affiliate {", page)
            self.assertIn(disclosure, page)
            self.assertIn(f'https://www.kkday.com/{locale}/product/productlist/', page)
            self.assertIn(f'data-affiliate-experiment="{experiment}"', page)
            self.assertIn('?cid=29581" target="_blank" rel="nofollow sponsored noopener"', page)

    def test_top(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pages = []
            for lang in ("zh-TW", "en"):
                out = Path(tmp) / f"{lang}.html"
                self.assertEqual(0, top.main(["--lang", lang, str(out)]))
                pages.append(out.read_text(encoding="utf-8"))
        self.check(*pages, "top_affiliate_click", "top_kkday")
        for page in pages:
            self.assertIn("JR%20PASS?cid=29581", page)

    def test_prefecture(self) -> None:
        records = [r for r in pref_ja.load_records(pref_ja.DEFAULT_MANHOLES) if r.get("prefecture") == "香川県"]
        with tempfile.TemporaryDirectory() as tmp:
            pages = []
            for lang in ("zh-TW", "en"):
                out = Path(tmp) / lang
                pref.generate_all(lang, records, {}, {}, pref.load_municipality_names(), out)
                pages.append((out / "kagawa" / "index.html").read_text(encoding="utf-8"))
        self.check(*pages, "prefecture_affiliate_click", "prefecture_kkday")
        self.assertIn("/en/product/productlist/Kagawa?cid=29581", pages[1])
        self.assertLess(pages[0].index('id="pokemon-heading"'), pages[0].index(ASIDE))

    def test_manhole(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pages = []
            for lang in ("zh-TW", "en"):
                out = Path(tmp) / lang
                manhole.main(["--lang", lang, "--output", str(out)])
                pages.append((out / "1" / "index.html").read_text(encoding="utf-8"))
        self.check(*pages, "manhole_affiliate_click", "manhole_kkday")
        self.assertIn("/en/product/productlist/Kagoshima?cid=29581", pages[1])
        self.assertIn("在KKday查看鹿兒島的行程與票券", pages[0])


if __name__ == "__main__":
    unittest.main()
