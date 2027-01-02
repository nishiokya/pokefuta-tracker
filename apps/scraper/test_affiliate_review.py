import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from apps.scraper import affiliate_config as config, kkday_affiliate as kk, rakuten_affiliate as rt
from apps.tools.affiliate.review import check, propose, targets


class AffiliateReviewTest(unittest.TestCase):
    def test_http_error_checks_the_final_product_before_marking_gone(self):
        url = "https://experiences.travel.rakuten.co.jp/experiences/63488"
        for code in (404, 410):
            for final, expected in (
                (url, "gone"),
                (url + "/?lang=ja", "gone"),
                (url + "1", "redirect"),
                ("https://example.org/experiences/63488", "redirect"),
            ):
                with self.subTest(code=code, final=final), patch(
                    "apps.tools.affiliate.review.urlopen", side_effect=HTTPError(final, code, "", {}, None)
                ):
                    self.assertEqual(check(url), expected)

    def test_redirected_blocks_still_stop_host_checks(self):
        for code in (403, 429):
            with patch("apps.tools.affiliate.review.urlopen",
                       side_effect=HTTPError("https://www.kkday.com/blocked", code, "", {}, None)):
                self.assertEqual(check("https://www.kkday.com/en/product/productlist/Kagawa"), f"http-{code}")

    def test_only_two_confirmed_days_create_proposal(self):
        url = "https://experiences.travel.rakuten.co.jp/experiences/63488"
        gone = {url: "gone"}
        for reports in [[gone], [gone, {}], [gone, {url: "http-403"}], [gone, {url: "unknown"}], [gone, {url: "redirect"}]]:
            self.assertEqual(config.CONFIG, propose(config.CONFIG, reports))
        result = propose(config.CONFIG, [gone, {url: "suspended"}])
        self.assertFalse(result["experiences"]["163"]["enabled"])
        self.assertIn(url, list(targets(config.CONFIG, {"links": {}})))
        self.assertNotIn(url, list(targets(result, {"links": {}})))
        self.assertFalse(any("afl.rakuten" in u or "cid=" in u for u in targets(result, {"links": {}})))

    def test_kkday_checks_keep_search_languages_separate(self):
        urls = set(targets(config.CONFIG, {"links": {}}))
        for locale in ("en", "zh-tw"):
            self.assertIn(f"https://www.kkday.com/{locale}/product/productlist/JR%20PASS", urls)
        self.assertIn("https://www.kkday.com/en/product/productlist/Kochi%20Japan", urls)
        self.assertNotIn("https://www.kkday.com/zh-tw/product/productlist/Kochi%20Japan", urls)

    def test_page_rules_do_not_leak(self):
        with patch.dict(config.CONFIG["pages"], {
            "zh-TW/manholes/1": {"variant": "test", "query": "鹿兒島 租車", "label": "租車 & 交通"},
            "ja/trip/kyoto": {"variant": "walk", "links": ["hotel"], "labels": {"rakuten_hotel": "宿を見る"}},
        }):
            def render(mid):
                return kk.block_html("zh-TW", event="click", surface="manhole_kkday",
                                     pref="鹿兒島縣", page=f"zh-TW/manholes/{mid}")
            self.assertIn("租車 &amp; 交通", render(1))
            self.assertIn('data-affiliate-variant="test"', render(1))
            self.assertNotIn("租車", render(2))
            html = rt.block_html("京都", event="click", surface="trip_area", page="ja/trip/kyoto",
                                 experience=rt.experience_for(["163"]))
            self.assertIn("宿を見る", html)
            self.assertNotIn("rakuten_rental_car", html)
            self.assertNotIn("京都水族館", html)

    def test_all_policies_are_valid(self):
        for page in config.CONFIG["defaults"] | config.CONFIG["pages"]:
            config.settings(page)
