#!/usr/bin/env python3
"""/features/（特集）の一覧ページと特集ページを生成する。

- 特集は dataset/features/<slug>.json に1本1ファイルで手書きする（書式は features.py）
- 蓋のカード・地図・見た目は /trip/ と同じく都道府県ページの部品を使う
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

try:
    from apps.scraper import generate_municipality_pages as muni_page
    from apps.scraper import generate_prefecture_pages as pref
    from apps.scraper import generate_summary_pages as summary
    from apps.scraper.generate_gallery_pages import (
        DEFAULT_TAGGED, EAGER_COUNT, FEATURES as GALLERY_FEATURES, GALLERY_PATH, GALLERY_TITLE,
        PHOTO_MEDIA_CSS, feature_photos, load_tagged,
    )
    from apps.scraper.municipalities import RANKING_MIN_MANHOLES, build_municipalities
    from apps.scraper.manhole_records import (
        clean_pokemons,
        load_photos,
        load_records,
        manhole_name,
    )
    from apps.scraper.page_html import (
        BASE_URL,
        breadcrumb_list,
        campaign_params,
        escape_attr,
        json_for_script,
    )
    from apps.scraper.features import (
        DEFAULT_FEATURES_DIR, FEATURES_BASE, article_date, date_label, feature_path, highlighted, load_features, safe_links,
    )
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    import generate_municipality_pages as muni_page
    import generate_prefecture_pages as pref
    import generate_summary_pages as summary
    from generate_gallery_pages import (
        DEFAULT_TAGGED, EAGER_COUNT, FEATURES as GALLERY_FEATURES, GALLERY_PATH, GALLERY_TITLE,
        PHOTO_MEDIA_CSS, feature_photos, load_tagged,
    )
    from municipalities import RANKING_MIN_MANHOLES, build_municipalities
    from manhole_records import (
        clean_pokemons,
        load_photos,
        load_records,
        manhole_name,
    )
    from page_html import (
        BASE_URL,
        breadcrumb_list,
        campaign_params,
        escape_attr,
        json_for_script,
    )
    from features import (
        DEFAULT_FEATURES_DIR, FEATURES_BASE, article_date, date_label, feature_path, highlighted, load_features, safe_links,
    )

ROOT = pref.ROOT
DEFAULT_OUTPUT = ROOT / "dist" / "features"
IMAGE_DIR = muni_page.IMAGE_DIR

_escape_attr = escape_attr
_json_for_script = json_for_script

FEATURE_CSS = """
    .feature-notes { margin: 0; padding: 0; list-style: none; display: grid; gap: 10px; }
    .feature-notes li { padding: 12px 14px; border-radius: 14px; background: #fffaf0; border: 1px solid #ece4d7; }
    .feature-notes a { font-weight: 850; }
    .feature-notes .feature-pokemon { display: block; margin-top: 2px; color: #62564a; font-size: .85rem; }
    .feature-notes p { margin: 6px 0 0; }
    .feature-status { display: inline-block; margin-left: 6px; padding: 1px 8px; border-radius: 999px;
      background: #a85b2e; color: #fff; font-size: .72rem; font-weight: 700; vertical-align: 1px; }
    .feature-section p { margin: 0 0 10px; line-height: 1.8; }
    .feature-section p:last-child { margin-bottom: 0; }
    .feature-section h3 { margin: 16px 0 6px; font-size: 1rem; }
    .feature-section ul, .feature-section ol { margin: 0 0 10px; padding-left: 1.4em; line-height: 1.8; }
    /* 本文の HTML（<slug>.html）には div を書けないので、表そのものを横スクロールさせて狭い画面ではみ出さない */
    .feature-section table { display: block; max-width: 100%; overflow-x: auto; margin: 0 0 10px;
      border-collapse: collapse; font-size: .92rem; }
    .feature-section th, .feature-section td { padding: 6px 10px; border-bottom: 1px solid #ece4d7;
      text-align: left; vertical-align: top; }
    .feature-section th { background: #fffaf0; white-space: nowrap; }
    .feature-timeline { margin: 0; padding: 0; list-style: none; display: grid; gap: 8px; }
    .feature-timeline li { display: grid; grid-template-columns: minmax(0, 11em) minmax(0, 1fr); gap: 4px 12px; }
    .feature-timeline time, .feature-timeline .feature-when { color: #a85b2e; font-weight: 850; }
    @media (max-width: 560px) { .feature-timeline li { grid-template-columns: minmax(0, 1fr); } }
    .feature-news { margin: 0; padding: 0; list-style: none; display: grid; gap: 10px; }
    .feature-news a { font-weight: 800; }
    .feature-news small { display: block; margin-top: 2px; color: #75685c; font-size: .8rem; }
    /* 一覧は縦1列（新しい順に上から読む）。PC は左に日付・見出し・枚数、右に蓋の写真を並べた行にする */
    .feature-grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; }
    @media (min-width: 700px) {
      .feature-card { grid-template-columns: minmax(0, 1fr) auto; column-gap: 16px; align-items: center; padding: 14px 18px; }
      .feature-card > :not(.stop-thumbs) { grid-column: 1; }
      .feature-card .stop-thumbs { grid-column: 2; grid-row: 1 / span 3; }
      .feature-card .stop-thumbs img, .feature-card .feature-thumb-empty { width: 40px; height: 40px; }
      .feature-card .feature-title { font-size: 1.05rem; }
    }
    .feature-card { display: grid; align-content: start; gap: 4px; padding: 12px 14px; border-radius: 14px; background: #fffaf0;
      border: 1px solid #ece4d7; color: inherit; text-decoration: none; }
    .feature-thumb-empty { display: inline-block; width: 32px; height: 32px; border-radius: 50%;
      background: repeating-linear-gradient(135deg, #ece4d7 0 6px, #f6f0e6 6px 12px); }
    .feature-card .feature-meta { color: #75685c; font-size: .75rem; }
    /* 新作（highlight_until 中）の欄。トップの「〇〇に新しいポケふた」から #new で飛んでくる */
    .feature-new { scroll-margin-top: 12px; }
    .feature-new .feature-card { background: #fff; border: 2px solid #a85b2e; }
    .feature-new .feature-meta::before { content: "新作"; display: inline-block; margin-right: 6px; padding: 0 8px;
      border-radius: 999px; background: #a85b2e; color: #fff; font-weight: 700; }
    .feature-card .feature-title { font-weight: 850; }
    .feature-card small { color: #62564a; font-size: .82rem; }
"""

FEATURE_INDEX_CSS = PHOTO_MEDIA_CSS + """
    .feature-index-hero::after { display: none; }
    .feature-index-hero h1 { margin-top: 0; }
    .feature-gallery { min-width: 0; }
    .feature-gallery-head, .feature-data-head {
      display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: 4px 16px;
      margin-bottom: 12px;
    }
    .feature-gallery-head h2, .feature-data-head h2 { margin: 0; }
    .feature-gallery-head a, .feature-data-head a { font-size: .84rem; font-weight: 800; text-decoration: none; }
    .feature-gallery-grid {
      display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: clamp(8px, 2vw, 16px);
    }
    .feature-gallery-card {
      display: flex; flex-direction: column; min-width: 0; overflow: hidden;
      border: 1px solid rgba(93,67,35,.18); border-radius: 14px;
      background: #fffaf0; color: inherit; text-decoration: none;
    }
    .feature-gallery-card:focus-visible { outline-offset: -3px; }
    .feature-gallery-media {
      display: flex; gap: 3px; height: clamp(100px, 17vw, 176px); background: #efe4cc;
    }
    .feature-gallery-preview { position: relative; flex: 1; min-width: 0; overflow: hidden; }
    .feature-gallery-preview .gl-plush { width: min(73%, clamp(82px, 13vw, 154px)); }
    .feature-gallery-preview .gl-lid { width: min(42%, clamp(52px, 9vw, 102px)); }
    .feature-gallery-copy {
      flex: 1; display: flex; flex-direction: column; gap: 6px; padding: 10px 12px;
    }
    .feature-gallery-copy h3 { margin: 0; font-size: clamp(.88rem, 2vw, 1.14rem); line-height: 1.4; }
    .feature-gallery-copy small { margin-top: auto; color: #5b4688; font-size: .78rem; font-weight: 800; }
    .feature-gallery-card:hover h3, .feature-ranking:hover h3 { text-decoration: underline; }
    .feature-ranking-grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; }
    .feature-ranking {
      display: grid; min-width: 0; gap: 8px; padding: 12px 14px; border-radius: 12px;
      background: #fff; border: 1px solid #ece4d7; color: inherit; text-decoration: none;
    }
    .feature-ranking h3 {
      display: flex; justify-content: space-between; gap: 8px; margin: 0; font-size: .96rem;
    }
    .feature-ranking h3 span { color: #176f68; }
    .feature-ranking ol { margin: 0; padding-left: 1.5em; font-size: .85rem; }
    .feature-ranking li::marker { color: #62564a; font-variant-numeric: tabular-nums; }
    .feature-ranking-row { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
    .feature-ranking-row b { color: #57408f; white-space: nowrap; font-variant-numeric: tabular-nums; }
    @media (min-width: 760px) {
      .feature-ranking-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    }
    @media (max-width: 599px) {
      .feature-gallery-preview + .feature-gallery-preview { display: none; }
      .feature-gallery-copy { padding: 9px; }
    }
"""


def _head(title: str, description: str, canonical: str, json_ld: dict, with_map: bool, *, index: bool = False) -> str:
    head = muni_page._head(title, description, canonical, json_ld, with_map)
    css = FEATURE_CSS + (FEATURE_INDEX_CSS if index else "")
    return head.replace("  </style>", f"{css}  </style>", 1)


def _to_feature_events(html: str) -> str:
    """県ページの部品は prefecture_* のイベント名を直書きしているので、特集の名前に変える。"""
    return html.replace('data-track="prefecture_', 'data-track="feature_').replace(
        'data-legacy-track="prefecture_', 'data-legacy-track="feature_'
    )


def _format_date(value: str) -> str:
    year, month, day = value.split("-")
    return f"{int(year)}年{int(month)}月{int(day)}日"


def _feature_date(feature: dict) -> str:
    """特集の日付の表示。日まで分からない回は date_text（例「2018年12月」）を使う。"""
    return feature.get("date_text") or _format_date(feature["published"])


THUMB_LIMIT = 6


def _thumbs_html(records: list[dict], image_dir: Path = IMAGE_DIR) -> str:
    """一覧の蓋の丸い画像。並べた順に最大6枚、写真の無い蓋は灰色の丸で置き、6枚を超えた分だけ「+n」。

    以前は写真のある蓋だけを並べて残りを「+n」にしていたので、5枚の特集で「+2」と出て
    （写真の無い2枚の意味だった）分かりにくかった。
    """
    if not records:
        return ""
    items = []
    for record in records[:THUMB_LIMIT]:
        url = pref.tile_image_url(str(record.get("id", "")), image_dir)
        items.append(
            f'<img src="{_escape_attr(url)}" alt="" width="40" height="40" loading="lazy" decoding="async">'
            if url else '<span class="feature-thumb-empty" aria-hidden="true"></span>'
        )
    rest = len(records) - THUMB_LIMIT
    more = (
        f'<span class="stop-thumb-more" title="ほか{rest}枚">+{rest}</span>' if rest > 0 else ""
    )
    return f'<span class="stop-thumbs">{"".join(items)}{more}</span>'


def _status_html(record: dict) -> str:
    if record.get("installed") is not False:
        return ""
    note = str(record.get("installation_note") or "設置予定")
    return f'<span class="feature-status">{escape(note)}</span>'


def _notes_html(feature: dict) -> str:
    items = []
    for item, record in zip(feature["manholes"], feature["records"]):
        mid = str(record["id"])
        pokemons = "・".join(clean_pokemons(record))
        note = f'<p>{escape(str(item["note"]))}</p>' if item.get("note") else ""
        items.append(
            f'<li><a href="/manholes/{quote(mid)}/" data-track="feature_manhole_click" '
            f'data-surface="feature_notes" data-destination="{_escape_attr(mid)}" '
            f'data-content-id="{_escape_attr(mid)}">{escape(manhole_name(record))}</a>'
            f'{_status_html(record)}'
            f'<span class="feature-pokemon">{escape(pokemons)}</span>{note}</li>'
        )
    return f'<ol class="feature-notes">{"".join(items)}</ol>'


def _timeline_html(feature: dict) -> str:
    """お披露目・設置予定など（timeline）。見出しの直後に置く。"""
    items = "".join(
        "<li>"
        + (f'<time datetime="{_escape_attr(item["date"])}">{escape(item["when"])}</time>'
           if item.get("date") else f'<span class="feature-when">{escape(item["when"])}</span>')
        + f'<span>{escape(item["text"])}</span></li>'
        for item in feature.get("timeline", [])
    )
    if not items:
        return ""
    return (
        '\n    <section aria-labelledby="timeline-heading">'
        f'\n      <h2 id="timeline-heading">{escape(feature.get("timeline_heading") or "お披露目と設置")}</h2>'
        f'\n      <ol class="feature-timeline">{items}</ol>'
        '\n    </section>\n'
    )


def _news_html(feature: dict) -> str:
    """公式発表・報道（news）。外部サイトなので別タブで開く。"""
    items = "".join(
        f'<li><a href="{_escape_attr(item["href"])}" target="_blank" rel="noopener noreferrer" '
        f'data-track="feature_news_click" data-surface="news" data-destination="{_escape_attr(item["source"])}">'
        f'{escape(item["title"])}</a>'
        f'<small>{escape(item["source"])}'
        + (f'・<time datetime="{_escape_attr(item["date"])}">{escape(_format_date(item["date"]))}</time>'
           if item.get("date") else "")
        + "</small></li>"
        for item in feature.get("news", [])
    )
    if not items:
        return ""
    return (
        '\n    <section aria-labelledby="news-heading">'
        '\n      <h2 id="news-heading">公式発表・ニュース</h2>'
        f'\n      <ul class="feature-news">{items}</ul>'
        '\n    </section>\n'
    )


def _sections_html(feature: dict) -> str:
    """手書きの読み物（sections か <slug>.html）。sections の本文は空行で段落に分ける。"""
    if feature.get("body_html"):
        # features.parse_body_html で許したタグだけに組み直してある
        return f"\n    {feature['body_html']}\n"
    html = []
    for i, section in enumerate(feature.get("sections", []), start=1):
        paragraphs = "".join(
            f"<p>{escape(p.strip())}</p>" for p in section["body"].split("\n\n") if p.strip()
        )
        html.append(
            f'\n    <section class="feature-section" aria-labelledby="section-{i}-heading">'
            f'\n      <h2 id="section-{i}-heading">{escape(section["heading"])}</h2>'
            f'\n      {paragraphs}'
            f'\n    </section>\n'
        )
    return "".join(html)


def _analytics_script(page_path: str, page_type: str, feature_slug: str = "", prefecture_slug: str = "") -> str:
    context = {"page_path": page_path, "site_type": "map", "page_type": page_type}
    if prefecture_slug:
        context["prefecture"] = prefecture_slug
    defaults = {"event_category": "feature", "surface": f"{page_type}_page"}
    if feature_slug:
        defaults["content_group"] = feature_slug
    return f"""  <script src="/assets/analytics.js?v=20261018a"></script>
  <script>
    window.PokefutaAnalytics.init({_json_for_script(context)});
    const featureEventDefaults = {_json_for_script(defaults)};
    function trackFeatureEvent(name, params) {{
      window.PokefutaAnalytics.trackEvent(name, Object.assign({{}}, featureEventDefaults, params || {{}}));
    }}
    window.PokefutaAnalytics.bindClickTracking(featureEventDefaults, {{ detail: true }});
  </script>
"""


def build_feature_page(feature: dict, photos: dict[str, dict], others: list[dict]) -> str:
    records = feature["records"]
    path = feature_path(feature)
    canonical = f"{BASE_URL}{path}"
    prefecture = feature.get("prefecture") or ""
    pref_slug = pref.PREFECTURE_SLUGS.get(prefecture, "")
    title = f"{feature['title']}｜ポケふた特集"
    description = feature.get("description") or feature.get("lead") or feature["title"]
    lead = feature.get("lead") or ""
    kicker = feature.get("kicker") or "特集"
    mapped = [r for r in records if isinstance(r.get("lat"), (int, float)) and isinstance(r.get("lng"), (int, float))]
    map_points = [
        {
            "id": str(r["id"]),
            "lat": r["lat"],
            "lng": r["lng"],
            "name": manhole_name(r),
            "pokemons": clean_pokemons(r),
            "is_preinstall": r.get("installed") is False,
            "photo_url": pref._photo_asset_url(r, photos[str(r["id"])]) if str(r["id"]) in photos else "",
        }
        for r in mapped
    ]
    cards_html = _to_feature_events(pref._manhole_cards(records, photos, pref_slug, keep_order=True))
    links = "".join(
        f'<a class="inline-link" href="{_escape_attr(link["href"])}"'
        + (' target="_blank" rel="noopener noreferrer"' if link.get("external") else "")
        + f' data-track="feature_related_click" data-surface="related"'
        f' data-destination="{_escape_attr(link["href"])}">{escape(str(link["text"]))}</a>'
        for link in safe_links(feature)
    )
    other_links = "".join(
        f'<a class="inline-link" href="{_escape_attr(feature_path(other))}" data-track="feature_other_click" '
        f'data-surface="related" data-destination="{_escape_attr(other["slug"])}">{escape(other["title"])}</a>'
        for other in others[:4]
    )
    json_ld = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": feature["title"],
        "description": description,
        **({"datePublished": article_date(feature)} if article_date(feature) else {}),
        "url": canonical,
    }
    if records:
        json_ld["mainEntity"] = {
            "@type": "ItemList",
            "numberOfItems": len(records),
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": i,
                    "url": f"{BASE_URL}/manholes/{quote(str(r['id']))}/",
                    "name": f"{manhole_name(r)}のポケふた",
                }
                for i, r in enumerate(records, start=1)
            ],
        }
    # お披露目直後で蓋がまだ無い特集は、蓋に頼る欄（見どころ・一覧・地図）を出さない
    notes_html = (
        f"""
    <section aria-labelledby="notes-heading">
      <h2 id="notes-heading">見どころ</h2>
      {_notes_html(feature)}
    </section>
"""
        if records else ""
    )
    list_html = (
        f"""
    <section id="manhole-list" aria-labelledby="manhole-heading">
      <h2 id="manhole-heading">この特集のポケふた</h2>
      <div class="manhole-grid">{cards_html}</div>
    </section>
"""
        if records else ""
    )
    map_html = (
        f"""
    <section aria-labelledby="map-heading">
      <h2 id="map-heading">地図で見る</h2>
      <div id="prefecture-map"></div>
    </section>
"""
        if map_points else ""
    )
    map_scripts = (
        """  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
    integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
"""
        + pref._map_script(map_points, campaign_params(pref_slug), "feature", "trackFeatureEvent")
        if map_points else ""
    )
    # Article とパンくずを @graph で並べる（Article は breadcrumb を持てない）
    article = {key: value for key, value in json_ld.items() if key != "@context"}
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            article,
            breadcrumb_list([
                ("ポケふた図鑑", f"{BASE_URL}/"),
                ("特集", f"{BASE_URL}{FEATURES_BASE}"),
                (feature["title"], canonical),
            ]),
        ],
    }
    return _head(title, description, canonical, graph, with_map=bool(map_points)) + f"""<body>
  <main class="page">
    <nav class="breadcrumb" aria-label="パンくず">
      <a href="/">ポケふた図鑑</a><span>›</span>
      <a href="{FEATURES_BASE}">特集</a><span>›</span>
      <span>{escape(feature['title'])}</span>
    </nav>
    <header class="hero">
      <div class="hero-main">
        <p class="hero-kicker">{escape(kicker)} <time datetime="{_escape_attr(feature['published'])}">{escape(_feature_date(feature))}{escape(date_label(feature))}</time></p>
        <h1>{escape(feature['title'])}</h1>
        {f'<p>{escape(lead)}</p>' if lead else ''}
        <div class="hero-actions">
          {'<a class="button primary" href="#manhole-list" data-track="feature_list_click" data-surface="hero" data-destination="manhole_list">ポケふたを見る</a>' if records else ''}
          {'<a class="button tertiary" href="#prefecture-map" data-track="feature_map_click" data-surface="hero" data-destination="feature_map">地図で見る</a>' if map_points else ''}
        </div>
      </div>
    </header>
{_timeline_html(feature)}{notes_html}{_sections_html(feature)}{list_html}{map_html}{_news_html(feature)}
    <section aria-labelledby="related-heading">
      <h2 id="related-heading">あわせて見る</h2>
      <div class="municipality-actions">
        {links}
        {other_links}
        <a class="inline-link" href="{FEATURES_BASE}" data-track="feature_index_click"
          data-surface="related" data-destination="feature_index">特集の一覧</a>
      </div>
    </section>
    <footer><a href="{FEATURES_BASE}">特集の一覧へ戻る</a></footer>
  </main>
{_analytics_script(path, "feature", feature['slug'], pref_slug)}{map_scripts}</body>
</html>
"""


def _gallery_hero(tagged: dict) -> str:
    cards = []
    for key, meta in GALLERY_FEATURES.items():
        photos = feature_photos(tagged, key)
        images = "".join(
            f'<span class="feature-gallery-preview">{meta["media"](photo, i * EAGER_COUNT)}</span>'
            for i, photo in enumerate(photos[:2])
        )
        media = f'<span class="feature-gallery-media" aria-hidden="true">{images}</span>' if images else ""
        count = f"写真{len(photos):,}枚を見る" if photos else "ギャラリーを見る"
        cards.append(
            f'<a class="feature-gallery-card" href="{GALLERY_PATH}{key}/" data-track="feature_card_click" '
            f'data-surface="gallery_hero" data-destination="{key}">'
            f'{media}<div class="feature-gallery-copy"><h3>{escape(meta["title"])}</h3>'
            f'<small>{count}</small></div></a>'
        )
    return (
        '<div class="feature-gallery" role="region" aria-labelledby="feature-gallery-heading">'
        '<div class="feature-gallery-head">'
        f'<h2 id="feature-gallery-heading">{escape(GALLERY_TITLE)}</h2>'
        f'<a href="{GALLERY_PATH}" data-track="feature_card_click" data-surface="gallery_hero" '
        'data-destination="gallery">ギャラリー一覧 <span aria-hidden="true">→</span></a></div>'
        f'<div class="feature-gallery-grid">{"".join(cards)}</div></div>'
    )


def _ranking_section(records: list[dict], pokemon_metadata: dict) -> str:
    active = [r for r in records if r.get("status", "active") == "active"]
    installed = [r for r in active if r.get("installed") is not False]
    stats = summary.build_stats(installed)
    # 市区町村ランキング側は設置予定も含むため、同じ集計対象を渡す。
    municipalities = build_municipalities(active, slugs={})
    pokemon = summary.build_pokemon_stats(installed, pokemon_metadata)["by_count"]
    categories = [
        ("都道府県別", "/summary/#ranking-heading", "prefecture_ranking",
         [(i, row["pref"], row["count"]) for i, row in enumerate(stats["ranking"][:3], 1)]),
        ("市区町村別", "/municipalities/#ranking-heading", "municipality_ranking",
         [(m.national_rank, m.name, m.count) for m in municipalities[:3] if m.count >= RANKING_MIN_MANHOLES]),
        ("ポケモン別", "/summary/#pokemon-ranking-heading", "pokemon_ranking",
         [(i, row["ja_name"], row["count"]) for i, row in enumerate(pokemon[:3], 1)]),
    ]
    cards = []
    for title, href, destination, entries in categories:
        items = "".join(
            f'<li value="{rank}"><span class="feature-ranking-row">'
            f'<span>{escape(name)}</span><b>{count:,}枚</b></span></li>'
            for rank, name, count in entries
        )
        listing = f"<ol>{items}</ol>" if items else ""
        cards.append(
            f'<a class="feature-ranking" href="{href}" data-track="feature_card_click" '
            f'data-surface="data_ranking" data-destination="{destination}">'
            f'<h3>{title}<span aria-hidden="true">→</span></h3>{listing}</a>'
        )
    overview = f'全国の設置データ（{stats["total"]:,}枚）' if stats["total"] else "全国の設置データ"
    return (
        '<section aria-labelledby="feature-data-heading">'
        '<div class="feature-data-head"><h2 id="feature-data-heading">データ・ランキング</h2>'
        '<a href="/summary/" data-track="feature_card_click" data-surface="data_ranking" '
        f'data-destination="summary">{overview} <span aria-hidden="true">→</span></a></div>'
        f'<div class="feature-ranking-grid">{"".join(cards)}</div></section>'
    )


def build_index_page(
    features: list[dict], today: date | None = None, *,
    tagged: dict | None = None, records: list[dict] | None = None, pokemon_metadata: dict | None = None,
) -> str:
    title = "ポケふた特集｜ポケふた図鑑"
    description = (
        "新しく設置・発表されたポケふた（ポケモンマンホール）や、テーマごとに集めたポケふたを"
        "特集としてまとめています。ぬいぐるみや雪景色のギャラリーと、全国の設置数・ランキングも掲載しています。"
    )
    canonical = f"{BASE_URL}{FEATURES_BASE}"

    def card(feature: dict) -> str:
        records = feature["records"]
        meta = " / ".join(filter(None, [
            _feature_date(feature) + ("" if date_label(feature) == "公開" else date_label(feature)),
            feature.get("prefecture"),
        ]))
        return (
            f'<a class="feature-card" href="{_escape_attr(feature_path(feature))}" data-track="feature_card_click" '
            f'data-surface="feature_index" data-destination="{_escape_attr(feature["slug"])}">'
            f'<span class="feature-meta">{escape(meta)}</span>'
            f'<span class="feature-title">{escape(feature["title"])}</span>'
            f'{_thumbs_html(records)}'
            f'<small>{f"ポケふた{len(records)}枚" if records else "設置場所の一覧"}</small></a>'
        )

    json_ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": "ポケふた特集",
        "description": description,
        "url": canonical,
        "hasPart": [
            {"@type": "Article", "headline": f["title"], "url": f"{BASE_URL}{feature_path(f)}",
             **({"datePublished": article_date(f)} if article_date(f) else {})}
            for f in features
        ],
        "breadcrumb": breadcrumb_list([
            ("ポケふた図鑑", f"{BASE_URL}/"),
            ("特集", canonical),
        ]),
    }
    # 新作は上の欄にまとめて目立たせ、下の一覧には重ねて出さない
    new = highlighted(features, today)
    new_slugs = {f["slug"] for f in new}
    rest = [f for f in features if f["slug"] not in new_slugs]
    cards = "".join(card(f) for f in rest) or '<p class="empty-state">特集はまだありません。</p>'
    new_html = (
        '\n    <section class="feature-new" id="new" aria-labelledby="feature-new-heading">'
        '\n      <h2 id="feature-new-heading">新しく置かれるポケふた</h2>'
        f'\n      <div class="feature-grid">{"".join(card(f) for f in new)}</div>'
        "\n    </section>"
    ) if new else ""
    return _head(title, description, canonical, json_ld, with_map=False, index=True) + f"""<body>
  <main class="page">
    <nav class="breadcrumb" aria-label="パンくず">
      <a href="/">ポケふた図鑑</a><span>›</span>
      <span>特集</span>
    </nav>
    <header class="hero feature-index-hero">
      <div class="hero-main">
        <h1>ポケふた特集</h1>
      </div>
      {_gallery_hero(tagged or {})}
    </header>{new_html}
    {_ranking_section(records or [], pokemon_metadata or {})}
    <section aria-labelledby="feature-list-heading">
      <h2 id="feature-list-heading">{"これまでの特集" if new else "特集の一覧"}</h2>
      <div class="feature-grid">{cards}</div>
    </section>
  </main>
{_analytics_script(FEATURES_BASE, "feature_index")}</body>
</html>
"""


def generate_all(
    records: list[dict], photos: dict[str, dict], output_dir: Path, features_dir: Path = DEFAULT_FEATURES_DIR,
    *, tagged: dict | None = None, pokemon_metadata: dict | None = None,
) -> list[dict]:
    by_id = {str(r.get("id", "")): r for r in records if r.get("status", "active") == "active"}
    features = load_features(by_id, features_dir)
    for feature in features:
        out = output_dir / feature["slug"]
        out.mkdir(parents=True, exist_ok=True)
        others = [f for f in features if f["slug"] != feature["slug"]]
        (out / "index.html").write_text(build_feature_page(feature, photos, others), encoding="utf-8")
    output_dir.mkdir(parents=True, exist_ok=True)
    index = build_index_page(features, tagged=tagged, records=records, pokemon_metadata=pokemon_metadata)
    (output_dir / "index.html").write_text(index, encoding="utf-8")
    return features


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manholes", type=Path, default=pref.DEFAULT_MANHOLES)
    parser.add_argument("--photos", type=Path, default=pref.DEFAULT_PHOTOS)
    parser.add_argument("--features", type=Path, default=DEFAULT_FEATURES_DIR)
    parser.add_argument("--tagged", type=Path, default=DEFAULT_TAGGED)
    parser.add_argument("--pokemon", type=Path, default=summary.POKEMON_METADATA_JSON)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    features = generate_all(
        load_records(args.manholes), load_photos(args.photos), args.output, args.features,
        tagged=load_tagged(args.tagged), pokemon_metadata=summary.load_pokemon_metadata_with_slugs(args.pokemon),
    )
    print(f"[generate_feature_pages] wrote {len(features)} feature pages + index to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
