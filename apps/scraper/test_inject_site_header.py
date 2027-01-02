import importlib.util
import re
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("inject_site_header.py")
SPEC = importlib.util.spec_from_file_location("inject_site_header", MODULE_PATH)
header = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(header)

inject = header.inject

BARE = "<!doctype html><html><head></head><body><main></main></body></html>"


class InjectSiteHeaderTest(unittest.TestCase):
    def test_shared_icons_replace_legacy_icons_on_nested_pages(self):
        html = BARE.replace('</head>', '<link rel="icon" href="/old-pin.svg"></head>')
        result = inject(html, asset_base='../../')
        self.assertNotIn('/old-pin.svg', result)
        self.assertIn('src="../../assets/brand-mark.svg"', result)
        self.assertIn('href="../../assets/favicon-48.png"', result)
        self.assertIn('href="../../assets/favicon.ico"', result)
        self.assertIn('href="../../assets/apple-touch-icon.png"', result)
        self.assertEqual(result, inject(result, asset_base='../../'))

    def test_injects_stylesheet_header_tabs_and_body_class(self):
        result = inject(BARE)
        self.assertIn('href="./assets/site-header.css?v=', result)
        self.assertIn('class="site-header"', result)
        self.assertIn('class="site-tabs"', result)
        self.assertIn('class="site-footer"', result)
        self.assertIn('<body class="has-site-header">', result)

        mark = re.search(r'<span[^>]*class="site-header__mark"[^>]*>', result)
        self.assertIsNotNone(mark)
        self.assertIn('aria-hidden="true"', mark.group(0))
        self.assertNotIn("DATABASE", result)

    def test_font_css_does_not_block_rendering(self):
        result = inject(BARE)
        font_links = re.findall(r'<link rel="stylesheet" href="https://fonts\.googleapis\.com/[^"]*"[^>]*>', result)
        # noscript の中の1本を除けば、描画を止めない media="print" だけ
        self.assertEqual(len(font_links), 2)
        self.assertIn('media="print" onload="this.media=\'all\'"', font_links[0])
        self.assertIn('<noscript>' + font_links[1] + '</noscript>', result)
        self.assertIn('<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>', result)
        self.assertEqual(result.count('fonts.googleapis.com/css2'), inject(result).count('fonts.googleapis.com/css2'))

    def test_pc_nav_order(self):
        result = inject(BARE)
        # スイッチャーのメニューにも同じ href が出るので、ナビの中だけを見る
        nav = re.search(r'<nav class="site-header__nav".*?</nav>', result, re.DOTALL).group(0)
        result = nav
        positions = [
            result.index('href="./map.html">地図</a>'),
            result.index('href="./prefectures/">都道府県</a>'),
            result.index('href="./pokemon/">ポケモン</a>'),
            result.index('href="./summary/">集計</a>'),
            result.index('href="./character_manholes.html">デザインふた</a>'),
        ]
        self.assertEqual(positions, sorted(positions))

    def test_abolished_character_manhole_term_never_appears(self):
        """
        キャラクターマンホールの呼び方は2層に決めてある（docs/DEVELOPMENT.md「用語」）:
        ナビ等のラベルは「デザインふた」、タイトル・見出し・本文は「キャラクターマンホール」。

        中間形の「キャラマンホール」は廃止した。以前はナビだけで
        キャラ蓋 / キャラマンホール / キャラクターマンホール / キャラMH の
        4通りが混在していたので、増殖を止めるためここで止める。
        """
        result = inject(BARE)
        self.assertIn("デザインふた", result)
        # 「キャラクターマンホール」を誤検知しないよう、直後が「クター」でないものだけを見る
        self.assertIsNone(re.search(r"キャラ(?!クター)マンホール", result))
        self.assertNotIn("キャラ蓋", result)
        self.assertNotIn("キャラMH", result)
        self.assertNotIn("キャラふた", result)

    # ── サイトスイッチャー ────────────────────────────────

    def test_brand_is_a_site_switcher(self):
        result = inject(BARE)
        self.assertIn('<details class="site-switch">', result)
        self.assertIn('class="site-header__brand-name">ポケふた', result)
        self.assertIn(">図鑑</span>", result)
        # 写真館へ渡る導線が図鑑側にも必ずあること（従来は片方向だった）
        self.assertIn('href="https://pokefuta.com/?from=data"><b>写真館</b>', result)
        # 図鑑ホームへのリンクは「いま図鑑にいる」というサイト単位の現在地。
        # 図鑑内のどのページでも付くので page は使わない
        self.assertIn('aria-current="true"', result)
        self.assertNotIn('aria-current="page"', result)

    # ── 下タブ ───────────────────────────────────────────

    def test_all_app_links_carry_the_referral_marker(self):
        """pokefuta.com への導線は必ず from=data を付ける（AGENTS.md）。

        都道府県ページからの流入もこのクロム経由になるため、1つでも欠けると
        着地側の source_app=tracker / p_data_referral と突き合わせられなくなる。
        """
        result = inject(BARE)
        links = re.findall(r'href="(https://pokefuta\.com[^"]*)"', result)
        self.assertTrue(links)
        for link in links:
            self.assertIn("from=data", link, f"from=data が無い: {link}")
        # 内部UTMは使わない
        self.assertNotIn("utm_", result)

    def test_stamp_tab_targets_the_stamp_book(self):
        """スタンプ帳タブの行き先。

        ログイン中は直接スタンプ帳へ。未ログインでも session-badge.js が
        redirect にスタンプ帳を積むので、ログイン後にそのまま辿り着く
        （現在の図鑑ページを積むと、もう一度タップさせることになる）。
        """
        result = inject(BARE)
        self.assertIn('data-stamp-page="https://pokefuta.com/visits?from=data"', result)

    def test_signup_opens_the_signup_tab(self):
        """ラベルが「新規登録」なのにログインタブが開く、を防ぐ。"""
        result = inject(BARE)
        self.assertIn('href="https://pokefuta.com/login?from=data&mode=signup">新規登録</a>', result)
        self.assertIn('href="https://pokefuta.com/login?from=data&mode=login">ログイン</a>', result)

    def test_map_only_links_are_reachable_from_the_switcher(self):
        """全画面地図ページはフッターに到達できないので、同じ導線をメニューにも常設する。"""
        result = inject(BARE)
        menu = result[result.index('site-switch__menu'):result.index("</details>")]
        self.assertIn("デザインふた", menu)
        self.assertIn("https://pokefuta.com/about?from=data", menu)
        self.assertIn("./privacy.html", menu)
        self.assertIn("https://x.com/pokemonmanhole", menu)

    def test_bottom_tabs_match_photo_site_roles(self):
        """左側が探す系（都道府県も含む）、右端がサイトをまたぐ導線、という並びを写真館と揃える。"""
        result = inject(BARE)
        tabs = re.findall(r'<a class="site-tab[^"]*"[^>]*>.*?<span>([^<]+)</span>', result, re.DOTALL)
        self.assertEqual(tabs, ["地図", "都道府県", "ポケモン", "ポケふた旅", "スタンプ帳"])
        self.assertIn('data-login-link data-stamp-page="https://pokefuta.com/visits?from=data"', result)

    def test_bottom_tabs_expose_stable_analytics_metadata(self):
        result = inject(BARE)
        self.assertIn('class="site-tabs" aria-label="サイト内タブ" data-nav-variant="trip_v1"', result)
        items = re.findall(r'data-nav-item="([^"]+)" data-nav-position="([^"]+)"', result)
        self.assertEqual(
            items,
            [("map", "1"), ("prefectures", "2"), ("pokemon", "3"), ("trip", "4"), ("stamp", "5")],
        )
        self.assertIn('<script src="./assets/site-header-analytics.js" defer></script>', result)
        # Android の「経路案内」に蓋の名前を出す（data-geo-label のリンクを geo: に差し替える）
        self.assertIn('<script src="./assets/geo-link.js" defer></script>', result)

    def test_geo_link_script_is_added_even_if_a_comment_mentions_it(self):
        # 県ページや地図のインラインスクリプトのコメントにファイル名が出てくる
        html = '<html><head></head><body><script>// assets/geo-link.js が geo: に差し替える</script></body></html>'
        result = inject(html)
        self.assertIn('<script src="./assets/geo-link.js" defer></script>', result)

    def test_does_not_duplicate_geo_link_script(self):
        html = '<html><head><script src="./assets/geo-link.js" defer></script></head><body></body></html>'
        result = inject(html)
        self.assertEqual(result.count('src="./assets/geo-link.js"'), 1)

    def test_script_name_in_inline_js_does_not_count_as_loaded(self):
        """都道府県ページに埋め込んだ JS のコメントで、ログイン表示のスクリプトが入らなくなりかけた（#1113）。"""
        for name in ("session-badge.js", "site-header-analytics.js", "geo-link.js"):
            with self.subTest(name=name):
                html = f'<html><head><script>// assets/{name} は待たない</script></head><body></body></html>'
                self.assertEqual(inject(html).count(f'<script src="./assets/{name}" defer></script>'), 1)

    def test_does_not_duplicate_site_header_analytics_script(self):
        html = '<html><head><script src="./assets/site-header-analytics.js" defer></script></head><body></body></html>'
        result = inject(html)
        self.assertEqual(result.count("site-header-analytics.js"), 1)

    def test_does_not_add_a_blank_script_line_when_scripts_already_exist(self):
        html = (
            '<html><head><script src="./assets/site-header-analytics.js" defer></script>'
            '<script src="./assets/session-badge.js" defer></script></head><body></body></html>'
        )
        result = inject(html)
        self.assertNotIn('</nav>\n\n\n</body>', result)

    def test_marks_active_tab_from_page_path(self):
        """図鑑にはアクティブ表現が一切無かったので、現在地を出せることを固定する。"""
        result = inject(BARE, page_path="summary/index.html")
        self.assertIn('<a class="site-header__link is-active" href="./summary/">', result)
        # 日本語の下タブに集計は無い（メニューから行く）ので、下タブはどれも active にしない
        self.assertEqual(result.count("is-active"), 1)

    def test_marks_features_tab_active_on_nested_feature_pages(self):
        result = inject(BARE, asset_base="../../", page_base="../../", page_path="features/gunma/index.html")
        self.assertIn('<a class="site-header__link is-active" href="../../features/">特集</a>', result)
        self.assertNotIn('<a class="site-header__link is-active" href="../../summary/">', result)
        self.assertNotIn('class="site-tab is-active"', result)

    def test_marks_trip_tab_active_on_trip_pages(self):
        result = inject(BARE, asset_base="../../", page_base="../../", page_path="trip/machida/index.html")
        self.assertIn('<a class="site-header__link is-active" href="../../trip/">ポケふた旅</a>', result)
        self.assertIn(
            '<a class="site-tab is-active" href="../../trip/" data-nav-item="trip" data-nav-position="4">',
            result,
        )
        self.assertEqual(result.count("is-active"), 2)

    def test_no_active_marker_for_unknown_page(self):
        result = inject(BARE, page_path="manholes/482/index.html")
        self.assertNotIn("is-active", result)

    def test_marks_active_pref_tab_on_prefecture_pages(self):
        """都道府県詳細ページ（/prefectures/<slug>/）にいる間は「都道府県」タブをアクティブにする。"""
        result = inject(BARE, page_path="prefectures/mie/index.html")
        self.assertIn('<a class="site-header__link is-active" href="./prefectures/">', result)
        self.assertIn('<a class="site-tab is-active" href="./prefectures/" data-nav-item="prefectures"', result)
        self.assertEqual(result.count("is-active"), 2)

    def test_marks_active_pref_tab_on_the_prefectures_index_page_itself(self):
        result = inject(BARE, page_path="prefectures/index.html")
        self.assertIn('<a class="site-header__link is-active" href="./prefectures/">', result)
        self.assertIn('<a class="site-tab is-active" href="./prefectures/" data-nav-item="prefectures"', result)

    # ── 認証 ─────────────────────────────────────────────

    def test_auth_is_separate_from_navigation(self):
        """認証ピルとナビ項目を分離したこと（ラベルが化けないこと）を固定する。"""
        result = inject(BARE)
        self.assertIn("data-auth-guest", result)
        self.assertIn("data-auth-user", result)
        self.assertIn("data-auth-name", result)
        self.assertIn(">ログイン</a>", result)
        self.assertIn(">新規登録</a>", result)
        self.assertIn('href="https://pokefuta.com/profile?from=data"', result)
        # 旧実装の「ログインボタンのラベルがスタンプ帳に化ける」は復活させない。
        # data-stamp-page（遷移先の差し替え）はナビ項目に必要なので残るが、
        # data-stamp-label（ラベルの差し替え）が戻ってきたらこのテストで落とす。
        self.assertNotIn("data-stamp-label", result)
        # 認証ピル自体はラベル差し替えの対象にしない
        self.assertNotIn("data-stamp-page", result[result.index('class="site-auth"'):result.index("</header>")])
        self.assertIn('<script src="./assets/session-badge.js" defer></script>', result)

    def test_footer_is_not_a_second_contentinfo(self):
        """既存ページは <footer role="contentinfo"> を持つ。注入分を <footer> にすると
        ラベルの無い contentinfo が2つになるので、中身に合わせて nav にする。"""
        result = inject(BARE)
        self.assertIn('<nav class="site-footer" aria-label="サイト内リンク">', result)
        self.assertNotIn('<footer class="site-footer"', result)

    def test_footer_note_says_unofficial_and_credits_the_official_site(self):
        """フッターの注記で、非公式のファンサイトであることと情報の出典を全ページ共通に出す。"""
        result = inject(BARE)
        note = re.search(r'<p class="site-footer__note">(.*?)</p>', result).group(1)
        self.assertIn("data.pokefuta.com", note)
        self.assertIn("非公式のファンサイトです", note)
        self.assertIn("ポケふた情報はポケモン公式サイトを参照しています", note)
        en = inject(BARE.replace("<html>", '<html lang="en">'))
        self.assertIn("Unofficial fan site · Poké Lid information is based on the official Pokémon website", en)
        ko = inject(BARE.replace("<html>", '<html lang="ko">'))
        self.assertIn("포켓몬 맨홀 정보는", ko)

    def test_footer_has_only_the_legal_links(self):
        """フッターは このサイトについて・プライバシー・お問い合わせ だけ（他の導線はメニューとヘッダーにある）。"""
        result = inject(BARE)
        footer = result[result.index('<nav class="site-footer"'):]
        links = re.findall(r'<a class="site-footer__link" href="([^"]+)"', footer)
        self.assertEqual(links, [
            "https://pokefuta.com/about?from=data", "./privacy.html", "https://pokefuta.com/about?from=data#contact",
        ])
        self.assertIn('class="site-footer__note"', footer)

    def test_info_and_x_links(self):
        result = inject(BARE)
        self.assertIn('href="https://pokefuta.com/about?from=data"', result)
        self.assertIn('href="./privacy.html"', result)
        self.assertIn('href="https://pokefuta.com/about?from=data#contact"', result)
        self.assertIn('href="https://x.com/pokemonmanhole"', result)

    def test_blog_link_replaces_x_icon_in_pc_header(self):
        result = inject(BARE)
        header = result[result.index('<header class="site-header">'):result.index("</header>")]
        # PC ヘッダー右のボタンは X ではなくブログ
        self.assertIn('class="site-header__icon site-header__icon--blog" href="https://mookie.hatenablog.com/"', header)
        self.assertNotIn("site-header__icon--x", header)
        self.assertIn('data-blog-link="header"', header)
        # スイッチャーのメニューは X だけ（ブログはほとんど押されないので外した）
        self.assertNotIn('data-blog-link="site_switch"', header)
        self.assertIn('href="https://x.com/pokemonmanhole"', header)
        # フッターは法的な3つだけ（ブログは PC ヘッダー、X はメニュー）
        footer = result[result.index('<nav class="site-footer"'):]
        self.assertNotIn('data-blog-link="footer"', footer)
        self.assertNotIn('href="https://x.com/pokemonmanhole"', footer)
        # 外部サイトなので新しいタブで開く
        self.assertEqual(result.count('href="https://mookie.hatenablog.com/" target="_blank" rel="noopener noreferrer"'), 1)

    def test_blog_link_says_japanese_on_translated_pages(self):
        result = inject('<html lang="en"><head></head><body></body></html>')
        self.assertIn('>Blog</a>', result)
        self.assertIn('Developer blog (Japanese, Hatena Blog)', result)

    # ── 既存の振る舞い ───────────────────────────────────

    def test_preserves_existing_body_classes(self):
        result = inject('<html><head></head><body class="map-page"></body></html>')
        self.assertIn('<body class="has-site-header map-page">', result)

    def test_does_not_duplicate_shared_header(self):
        shared = '<html><head></head><body><header class="site-header"></header></body></html>'
        self.assertEqual(inject(shared), shared)

    def test_replaces_legacy_top_header(self):
        legacy = """<html><head>
<script src="./assets/session-badge.js" defer></script>
</head><body class="top-page">
<header class="top-app-bar">
  <div><span>ページ固有ヘッダー</span></div>
</header>
<main>本文</main>
</body></html>"""
        result = inject(legacy)
        self.assertIn('href="./assets/site-header.css?v=', result)
        self.assertIn('<body class="has-site-header top-page">', result)
        self.assertNotIn("top-app-bar", result)
        self.assertNotIn("ページ固有ヘッダー", result)
        self.assertEqual(result.count('class="site-header"'), 1)
        self.assertEqual(result.count('class="site-tabs"'), 1)
        self.assertEqual(result.count("session-badge.js"), 1)

    def test_skips_redirect_documents(self):
        redirect = '<!doctype html><meta http-equiv="refresh" content="0; url=/">'
        self.assertEqual(inject(redirect), redirect)

    def test_chrome_goes_before_body_close(self):
        result = inject(BARE)
        self.assertLess(result.index('class="site-footer"'), result.index("</body>"))
        self.assertLess(result.index('class="site-tabs"'), result.index("</body>"))
        self.assertLess(result.index("<main>"), result.index('class="site-tabs"'))

    def test_uses_relative_paths_for_nested_localized_page(self):
        html = '<html lang="en"><head></head><body></body></html>'
        result = inject(html, asset_base="../../../", page_base="../../")
        self.assertIn('href="../../../assets/site-header.css?v=', result)
        self.assertIn('href="../../map.html">Map</a>', result)
        self.assertIn('href="../../prefectures/">Prefectures</a>', result)
        self.assertIn('href="../../summary/">Stats</a>', result)
        self.assertRegex(result, r'href="../../summary/" data-nav-item="summary" data-nav-position="4">.*<span>Stats</span>')
        self.assertIn('data-nav-variant="baseline_v1"', result)
        self.assertIn('href="../../pokemon/">Pokémon</a>', result)
        self.assertIn('href="../../../character_manholes.html">Characters</a>', result)
        self.assertIn('src="../../../assets/session-badge.js"', result)
        self.assertIn(">Login</a>", result)
        self.assertIn(">Sign up</a>", result)
        self.assertIn("<b>Album</b>", result)
        self.assertEqual(result.count('class="site-header__link'), 5)

    def test_every_language_has_the_same_label_keys(self):
        """翻訳漏れがあると .format() が KeyError で落ちるので先に検知する。"""
        expected = set(header.LABELS["ja"])
        for language, labels in header.LABELS.items():
            self.assertEqual(set(labels), expected, f"{language} のラベルが不足/余分")

    def test_injects_for_every_supported_language(self):
        for language in header.LABELS:
            with self.subTest(language=language):
                html = f'<html lang="{language}"><head></head><body></body></html>'
                result = inject(html)
                self.assertIn('class="site-header"', result)
                self.assertIn('class="site-tabs"', result)


if __name__ == "__main__":
    unittest.main()


class GalleryLinkTest(unittest.TestCase):
    """みんなのマンホール写真ギャラリー（/gallery/）は日本語のページだけなので、日本語のヘッダーにだけ出す。"""

    PAGE_JA = '<!doctype html><html lang="ja"><head></head><body><main>x</main></body></html>'
    PAGE_EN = '<!doctype html><html lang="en"><head></head><body><main>x</main></body></html>'

    def test_japanese_header_links_to_features_and_gallery(self):
        result = header.inject(self.PAGE_JA, asset_base="../", page_base="../", page_path="summary/index.html")
        self.assertIn('<a class="site-header__link" href="../features/">特集</a>', result)
        self.assertIn('<a class="site-header__link" href="../gallery/">ギャラリー</a>', result)
        self.assertIn('<a class="site-switch__sub" href="../gallery/">写真ギャラリー</a>', result)
        self.assertNotIn('<a class="site-footer__link" href="../gallery/">', result)
        self.assertIn('<a class="site-header__link" href="../trip/">ポケふた旅</a>', result)
        self.assertEqual(result.count('class="site-header__link'), 8)
        # SP の下タブから外した特集と集計はメニュー（プルダウン）から行ける
        menu = result[result.index("site-switch__menu"):result.index("</details>")]
        self.assertIn('<a class="site-switch__sub" href="../features/">特集</a>', menu)
        self.assertIn('<a class="site-switch__sub" href="../summary/">集計</a>', menu)
        # SP の下タブは5つのまま
        self.assertEqual(len(re.findall(r'<a class="site-tab[ "]', result)), 5)

    def test_gallery_pages_mark_the_link_active(self):
        result = header.inject(self.PAGE_JA, asset_base="../../", page_base="../../", page_path="gallery/plush/index.html")
        self.assertIn('<a class="site-header__link is-active" href="../../gallery/">ギャラリー</a>', result)

    def test_other_languages_do_not_link_to_the_japanese_gallery(self):
        result = header.inject(self.PAGE_EN, asset_base="../", page_base="./", page_path="index.html")
        self.assertNotIn("gallery/", result)
        self.assertNotIn("features/", result)
        self.assertNotIn("trip/", result)

