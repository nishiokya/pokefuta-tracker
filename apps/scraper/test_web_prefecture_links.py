import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class WebPrefectureLinksTest(unittest.TestCase):
    def test_top_prefecture_links_use_helper_relative_paths(self) -> None:
        source = (ROOT / "apps/web/index.template.html").read_text(encoding="utf-8")
        self.assertIn("window.getPrefecturePageUrl = function(prefecture)", source)
        self.assertIn('" href="\' + window.getPrefecturePageUrl(pref) + \'"', source)
        self.assertNotIn('href="/prefectures/', source)

    def test_ja_top_prefecture_links_are_static_relative_paths(self) -> None:
        """日本語トップは都道府県リンクを生成時に静的HTMLへ入れる（クロールされるように）。"""
        source = (ROOT / "apps/web/index.html").read_text(encoding="utf-8")
        self.assertIn('href="prefectures/hokkaido/"', source)
        self.assertIn('href="prefectures/"', source)
        self.assertNotIn('href="/prefectures/', source)

    def test_language_pages_are_linked_with_lang_path(self) -> None:
        """言語ごとに存在するページを BASE_PATH で参照しないこと。

        BASE_PATH は言語ディレクトリでは '../' になるため、map.html や pokemon/ を
        これで参照すると /en/ のリンクが日本語版へ飛ぶ（実際に起きていた）。
        言語別に存在するページは LANG_PATH（常に './'）で参照する。
        """
        source = (ROOT / "apps/web/index.template.html").read_text(encoding="utf-8")
        for page in ("map.html", "index.html", "pokemon/"):
            with self.subTest(page=page):
                self.assertNotIn(f"%%BASE_PATH%%{page}", source)
                self.assertIn(f"%%LANG_PATH%%{page}", source)
        # JS 側も同様。BASE_PATH + 'map.html' は日本語版へ飛ぶ
        self.assertNotIn("BASE_PATH + 'map.html", source)
        self.assertIn("LANG_PATH + 'map.html", source)
        self.assertIn("var LANG_PATH = '%%LANG_PATH%%';", source)

    def test_root_only_resources_keep_base_path(self) -> None:
        """ルート直下にしか無いものは BASE_PATH のままであること。"""
        source = (ROOT / "apps/web/index.template.html").read_text(encoding="utf-8")
        for resource in ("assets/theme.css", "character_manholes.html"):
            with self.subTest(resource=resource):
                self.assertIn(f"%%BASE_PATH%%{resource}", source)
        # 県ページは訳した言語にもあるので、言語ごとに起点を変える PREF_PAGE_BASE で参照する
        self.assertNotIn("%%BASE_PATH%%prefectures/", source)
        self.assertIn("%%PREF_PAGE_BASE%%prefectures/", source)
        for resource in ("pokefuta.ndjson", "manhole/image/", "api/top-feed.json"):
            with self.subTest(resource=resource):
                self.assertIn(f"BASE_PATH + '{resource}", source)

    def test_every_language_defines_both_paths(self) -> None:
        import json
        for path in sorted((ROOT / "apps/web/i18n").glob("strings.*.json")):
            with self.subTest(lang=path.name):
                data = json.loads(path.read_text(encoding="utf-8"))
                self.assertIn("BASE_PATH", data)
                self.assertEqual(data.get("LANG_PATH"), "./")

    def test_map_copy_has_prefecture_page_helper(self) -> None:
        source = (ROOT / "apps/web/map.html").read_text(encoding="utf-8")
        self.assertIn("function getPrefecturePageUrl(prefecture)", source)
        self.assertIn("return slug ? `prefectures/${encodeURIComponent(slug)}/` : '';", source)
        self.assertIn("anchor.textContent = UI_TEXT.prefectureSite;", source)

    def test_map_template_uses_localized_prefecture_paths(self) -> None:
        source = (ROOT / "apps/web/map.template.html").read_text(encoding="utf-8")
        self.assertIn("function getPrefecturePageUrl(prefecture)", source)
        self.assertIn("%%PREF_PAGE_BASE%%prefectures/${encodeURIComponent(slug)}/", source)
        self.assertIn("anchor.textContent = UI_TEXT.prefectureSite;", source)

    def test_map_page_has_its_own_title_and_description(self) -> None:
        """地図ページはトップと別のメタを持つこと。

        map.template.html は index.template.html と同じ %%PAGE_TITLE%% /
        %%META_DESCRIPTION%% を使っており、他4言語では /xx/ と
        /xx/map.html の title・description が完全に同一だった。
        canonical を map.html 自身に向けた以上、同一メタの indexable な
        URL が2つできてしまう。
        """
        import json

        source = (ROOT / "apps/web/map.template.html").read_text(encoding="utf-8")
        self.assertIn("<title>%%MAP_PAGE_TITLE%%</title>", source)
        self.assertNotIn("%%PAGE_TITLE%%", source)
        self.assertNotIn("%%META_DESCRIPTION%%", source)

        # ja は build_i18n.LANGS に無く（map.html を手で保守している）、
        # strings.ja.json は他にも多数のキーを持たない。対象は実際に
        # ビルドされる4言語だけ。
        for lang in ("en", "zh-TW", "zh-CN", "ko"):
            path = ROOT / "apps/web/i18n" / f"strings.{lang}.json"
            with self.subTest(lang=lang):
                data = json.loads(path.read_text(encoding="utf-8"))
                for key in ("MAP_PAGE_TITLE", "MAP_META_DESCRIPTION"):
                    self.assertIn(key, data)
                self.assertNotEqual(data["MAP_PAGE_TITLE"], data["PAGE_TITLE"])
                self.assertNotEqual(
                    data["MAP_META_DESCRIPTION"], data["META_DESCRIPTION"]
                )

    def test_map_canonical_points_a_lid_to_its_detail_page(self) -> None:
        """?manhole= の地図の canonical は、その蓋の詳細ページにする（トップにも地図自身にもしない）。

        以前は ?manhole= を開くと canonical がトップへ書き換わっていた（PR #452 で地図自身に直した）。
        地図自身にしていたら、蓋ごとの map.html?manhole= が約500 URL 索引され、詳細ページ・ポケモンの
        ページと競合した（2026-12-29）。手編集の map.html と、多言語のもとになる map.template.html の
        両方を見て、片方だけ直して食い違う事故を防ぐ。
        """
        expected = {
            "map.html": "`${window.location.origin}/manholes/${encodeURIComponent(manholeId)}/`",
            "map.template.html": "`${window.location.origin}%%MANHOLE_PAGE_PREFIX%%manholes/${encodeURIComponent(manholeId)}/`",
        }
        for filename, detail_url in expected.items():
            with self.subTest(filename=filename):
                source = (ROOT / "apps/web" / filename).read_text(encoding="utf-8")
                self.assertIn(detail_url, source)
                self.assertIn("const canonicalUrl = window.buildManholeDetailUrl(manhole.id);", source)
                self.assertIn("'url': window.buildManholeDetailUrl(manhole.id)", source)
                self.assertNotIn("?manhole=${encodeURIComponent(manhole.id)}`", source)
                self.assertNotIn("`${window.SITE_BASE_URL}?manhole=", source)

    def test_translated_map_points_a_prefecture_to_its_prefecture_page(self) -> None:
        """多言語の地図の ?pref= も県ページを canonical にする（日本語の map.html と同じ）。"""
        source = (ROOT / "apps/web/map.template.html").read_text(encoding="utf-8")
        self.assertIn("`${window.location.origin}%%PREF_PAGE_PREFIX%%prefectures/${prefSlug}/`", source)
        self.assertNotIn("`${mapPageUrl}?pref=${encodeURIComponent(prefecture)}`", source)

    def test_i18n_build_fills_detail_and_prefecture_prefixes_by_language(self) -> None:
        """訳した詳細・県ページがある言語（en・zh-TW）は自分の言語、無い言語（ko・zh-CN）は日本語版へ。"""
        import importlib.util
        import tempfile
        spec = importlib.util.spec_from_file_location("build_i18n", ROOT / "tools/build_i18n.py")
        build_i18n = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build_i18n)
        expected = {"en": "/en/", "zh-TW": "/zh-TW/", "ko": "/", "zh-CN": "/"}
        for lang, prefix in expected.items():
            with self.subTest(lang=lang), tempfile.TemporaryDirectory() as tmp:
                strings = json.loads((ROOT / f"apps/web/i18n/strings.{lang}.json").read_text(encoding="utf-8"))
                original = build_i18n.DIST
                build_i18n.DIST = Path(tmp)
                try:
                    build_i18n.build_template(ROOT / "apps/web/map.template.html", "map.html", lang, strings, {})
                finally:
                    build_i18n.DIST = original
                html = (Path(tmp) / lang / "map.html").read_text(encoding="utf-8")
                self.assertIn(f"${{window.location.origin}}{prefix}manholes/", html)
                self.assertIn(f"${{window.location.origin}}{prefix}prefectures/", html)
                self.assertNotIn("%%MANHOLE_PAGE_PREFIX%%", html)
                self.assertNotIn("%%PREF_PAGE_PREFIX%%", html)

    def test_map_photo_authors_link_to_public_stamp_books(self) -> None:
        for filename in ("map.html", "map.template.html"):
            with self.subTest(filename=filename):
                source = (ROOT / "apps/web" / filename).read_text(encoding="utf-8")
                self.assertIn("function getPosterProfileUrl(publicUserId)", source)
                self.assertIn("photoMeta?.public_user_id", source)
                self.assertIn(
                    "https://pokefuta.com/users/${encodeURIComponent(id)}/visits",
                    source,
                )
                self.assertIn('<a class="travel-popup-photo-author"', source)
                self.assertNotIn(
                    'aria-label="${escapeHtml(displayName)}さんの公開スタンプ帳を開く"',
                    source,
                )


class TranslatedPrefecturePageLinksTest(unittest.TestCase):
    def test_map_links_to_translated_prefecture_pages_only_where_they_exist(self) -> None:
        """訳した県ページがある言語の地図は /<lang>/prefectures/ へ、無い言語は日本語版へ。"""
        import importlib.util
        import tempfile

        spec = importlib.util.spec_from_file_location("build_i18n", ROOT / "tools/build_i18n.py")
        build_i18n = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build_i18n)
        with tempfile.TemporaryDirectory() as tmp:
            build_i18n.DIST = Path(tmp)
            for lang, base in (("en", "./"), ("zh-TW", "./"), ("ko", "../")):
                build_i18n.build(lang)
                html = (Path(tmp) / lang / "map.html").read_text(encoding="utf-8")
                self.assertIn(f"`{base}prefectures/${{encodeURIComponent(slug)}}/`", html, lang)
                self.assertNotIn("%%PREF_PAGE_BASE%%", html)


if __name__ == "__main__":
    unittest.main()
