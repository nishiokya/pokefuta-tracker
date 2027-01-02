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
    from apps.scraper import generate_trip_pages as trip
    from apps.scraper.generate_gallery_pages import (
        DEFAULT_TAGGED, FEATURES as GALLERY_FEATURES, GALLERY_PATH, PHOTO_MEDIA_CSS, feature_photos, load_tagged_payload,
    )
    from apps.scraper.visit_durations import (
        DEFAULT_DURATIONS, DEFAULT_TRIP_AREAS, entry_range, find_entry, load_durations, load_trip_areas, travel_mode,
        trip_path,
    )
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
    import generate_trip_pages as trip
    from generate_gallery_pages import (
        DEFAULT_TAGGED, FEATURES as GALLERY_FEATURES, GALLERY_PATH, PHOTO_MEDIA_CSS, feature_photos, load_tagged_payload,
    )
    from visit_durations import (
        DEFAULT_DURATIONS, DEFAULT_TRIP_AREAS, entry_range, find_entry, load_durations, load_trip_areas, travel_mode,
        trip_path,
    )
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
    .feature-card .feature-title { font-weight: 850; }
    .feature-card small { color: #62564a; font-size: .82rem; }
"""

FEATURE_INDEX_CSS = PHOTO_MEDIA_CSS + """
    /* 一覧ページ。上から「次に行く街」「新作」「楽しみ方」「これまでの新作」の順（2026-12-28） */
    .fi-lead {
      margin-top: 14px; padding: 24px; border-radius: 24px; background: #4b3478; color: #fff;
      display: grid; grid-template-columns: minmax(0, 1fr); gap: 20px;
    }
    .fi-lead h1 { margin: 0; }
    .fi-kicker { margin: 0 0 4px; font-size: .9rem; font-weight: 700; color: #e4d9fa; }
    .fi-lead-pick { display: grid; gap: 16px; color: #fff; text-decoration: none; }
    .fi-lead-pick h2 { margin: 0; font-size: 1.4rem; line-height: 1.35; }
    .fi-lead-pick p { margin: 4px 0 0; }
    .fi-route { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
    .fi-route span { position: relative; display: block; }
    .fi-route img, .fi-lids img {
      display: block; width: 100%; height: auto; aspect-ratio: 1; border-radius: 50%; object-fit: cover;
    }
    .fi-route b {
      position: absolute; left: 0; top: 0; width: 28px; height: 28px; border-radius: 50%;
      background: #5fe3a1; color: #14241b; font-size: .95rem; line-height: 28px; text-align: center;
    }
    .fi-button {
      display: flex; align-items: center; justify-content: center; min-height: 48px; margin-top: 14px; padding: 0 16px;
      border-radius: 10px; background: #5fe3a1; color: #14241b; font-weight: 800;
    }
    .fi-lead-pick:hover .fi-button { background: #8bf0bd; }
    .fi-lead a:focus-visible { outline: 3px solid #fff; outline-offset: 4px; border-radius: 10px; }
    .fi-more { display: inline-flex; align-items: center; min-height: 44px; font-weight: 800; }
    .fi-photo { display: block; width: 100%; aspect-ratio: 1; object-fit: cover; border-radius: 12px; background: #e9e3d6; }
    /* 移動手段の切り替え。JS なしで動くよう radio と :checked だけで出し分ける */
    .fi-modes { display: flex; flex-wrap: wrap; gap: 8px; margin: 0; padding: 0; border: 0; }
    .fi-modes legend { padding: 0; margin-bottom: 8px; color: #62564a; font-size: .88rem; }
    .fi-modes label { position: relative; cursor: pointer; }
    .fi-modes input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
    .fi-modes span {
      display: flex; align-items: center; min-height: 44px; padding: 0 16px; border: 2px solid #4b3478;
      border-radius: 22px; background: #fff; color: #4b3478; font-size: .94rem; font-weight: 800;
    }
    .fi-modes input:checked + span { background: #4b3478; color: #fff; }
    .fi-modes input:focus-visible + span { outline: 3px solid #176f68; outline-offset: 2px; }
    .fi-trips { display: none; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px 12px; margin: 16px 0 4px; }
    .fi-go:has(input[value="walk"]:checked) .fi-trips[data-mode="walk"],
    .fi-go:has(input[value="bus"]:checked) .fi-trips[data-mode="bus"],
    .fi-go:has(input[value="car"]:checked) .fi-trips[data-mode="car"] { display: grid; }
    .fi-trip, .fi-theme { min-width: 0; color: inherit; text-decoration: none; }
    .fi-theme > span { display: block; }
    .fi-trip b, .fi-theme b { color: #201b16; display: block; margin-top: 8px; line-height: 1.4; }
    .fi-trip span, .fi-theme span span { display: block; color: #62564a; font-size: .88rem; line-height: 1.5; }
    .fi-trip .fi-count { color: #57408f; font-weight: 800; }
    .fi-trip:hover b, .fi-theme:hover b, .fi-new-row:hover b { text-decoration: underline; }
    /* 新作。トップの「〇〇に新しいポケふた」から #new で飛んでくる */
    section.fi-new { background: #d9f7e7; border-color: #b5e6cb; scroll-margin-top: 12px; }
    .fi-new-lead { display: grid; gap: 16px; color: #14241b; text-decoration: none; }
    .fi-new-lead h3 { margin: 2px 0 0; font-size: 1.3rem; line-height: 1.35; }
    .fi-new-lead:hover h3 { text-decoration: underline; }
    .fi-new-date { color: #22583d; font-size: .88rem; font-weight: 700; }
    .fi-lids { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; }
    .fi-lids > * { grid-column: span 2; }
    .fi-lids[data-rest="2"] > :nth-child(-n+2) { grid-column: span 3; }
    .fi-lids[data-rest="1"] > :first-child { grid-column: 2 / span 4; }
    .fi-lids .feature-thumb-empty, .fi-new-row .feature-thumb-empty { width: 100%; height: auto; aspect-ratio: 1; }
    .fi-new-rows { display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; margin-top: 18px; }
    .fi-new-row {
      display: grid; grid-template-columns: 64px minmax(0, 1fr); gap: 12px; align-items: center;
      color: #14241b; text-decoration: none;
    }
    .fi-new-row img { display: block; width: 64px; height: 64px; border-radius: 50%; object-fit: cover; }
    .fi-new-row b { display: block; line-height: 1.45; }
    .fi-themes { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px 12px; }
    .fi-theme .fi-round { border-radius: 50%; }
    .fi-theme .fi-media { position: relative; display: block; aspect-ratio: 1; overflow: hidden; border-radius: 12px; background: #e9e3d6; }
    .fi-theme .gl-media--whole img { object-fit: cover; }
    /* スマホは特集を1行、ギャラリーを2列。PC はどれも写真の右に文字を置いて横に並べる */
    .fi-theme--row { grid-column: 1 / -1; display: grid; grid-template-columns: 120px minmax(0, 1fr); gap: 16px; align-items: center; }
    .fi-theme-links { margin: 14px 0 0; padding: 0; list-style: none; border-top: 1px solid #ece4d7; }
    .fi-theme-links a { display: flex; align-items: center; min-height: 48px; font-weight: 800; }
    .fi-theme-links li + li { border-top: 1px solid #ece4d7; }
    .fi-year { border-top: 1px solid #ece4d7; }
    .fi-year summary {
      display: flex; align-items: center; justify-content: space-between; min-height: 48px;
      cursor: pointer; font-weight: 800; list-style: none;
    }
    .fi-year summary::-webkit-details-marker { display: none; }
    .fi-year summary span { color: #57408f; font-size: .9rem; }
    .fi-year summary span::after { content: "＋"; display: inline-block; width: 1.6em; text-align: right; }
    .fi-year[open] summary span::after { content: "−"; }
    .fi-year[open] { padding-bottom: 14px; }
    @media (min-width: 760px) {
      .fi-lead-pick { grid-template-columns: minmax(0, 1fr) minmax(0, 1.1fr); gap: 32px; align-items: center; }
      .fi-lead { padding: 32px; }
      .fi-trips { grid-template-columns: repeat(4, minmax(0, 1fr)); }
      .fi-trips .fi-photo { aspect-ratio: 4 / 3; }
      /* 風景写真が無いエリアは正方形の蓋で代用する。蓋いっぱいの画像なので切り抜かず全体を出す */
      .fi-trips .fi-photo--lid { object-fit: contain; }
      .fi-themes { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 20px; }
      .fi-theme { grid-column: auto; display: grid; grid-template-columns: 120px minmax(0, 1fr); gap: 16px; align-items: center; }
      .fi-new-lead { grid-template-columns: minmax(0, 1fr) minmax(0, 1.6fr); align-items: center; }
      .fi-lids, .fi-lids[data-rest] { display: flex; }
      .fi-lids > * { flex: 1 1 0; min-width: 0; }
      .fi-new-rows { grid-template-columns: repeat(2, minmax(0, 1fr)); }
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


TRIP_MODES = (("walk", "歩いて"), ("bus", "バス・自転車で"), ("car", "車で"))
TRIPS_PER_MODE = 4
LATEST_LIMIT = 3
INDEX_GALLERIES = ("snow", "plush")


def _card_attrs(surface: str, destination: str) -> str:
    return (
        f'data-track="feature_card_click" data-surface="{surface}" '
        f'data-destination="{_escape_attr(destination)}"'
    )


def _lid_html(record: dict, sizes: str, image_dir: Path = IMAGE_DIR) -> str:
    url = pref.tile_image_url(str(record.get("id", "")), image_dir)
    if not url:
        return '<span class="feature-thumb-empty" aria-hidden="true"></span>'
    names = "・".join(clean_pokemons(record))
    alt = f"{names}のポケふた" if names else "ポケふた"
    return pref.card_image(url, size=360, sizes=sizes, alt=alt)


def measured_trips(records: list[dict], areas: list[dict], durations: dict) -> list[dict]:
    """所要時間の目安があるエリア。回った人が多い順（visit_durations.json の並び）。"""
    by_id = {str(r.get("id", "")): r for r in records}
    rank = {",".join(e["manhole_ids"]): i for i, e in enumerate(durations.get("entries", []))}
    trips = []
    for area in areas:
        rs = trip.area_records(area, by_id)
        entry = find_entry(rs, durations) if rs else None
        if entry:
            trips.append({
                "area": area, "records": rs, "entry": entry, "mode": travel_mode(rs),
                "rank": rank[",".join(entry["manhole_ids"])],
            })
    return sorted(trips, key=lambda t: t["rank"])


def _lead_html(lead: dict | None) -> str:
    """歩いて回れるエリアのうち枚数がいちばん多い1つを、回る順番の番号つきで大きく出す。"""
    head = '<p class="fi-kicker">ポケふた特集</p><h1>次はどこの<wbr>ポケふたへ<wbr>行く？</h1>'
    if not lead:
        return f'<header class="fi-lead"><div>{head}</div></header>'
    area, records = lead["area"], lead["records"]
    route, _ = trip.area_route(records, lead["entry"])
    stops = "".join(
        f'<span>{_lid_html(record, "(min-width: 760px) 180px, 30vw").replace("lazy", "eager", 1)}<b>{n}</b></span>'
        for n, record in enumerate(route[:6], 1)
    )
    return (
        f'<header class="fi-lead"><div>{head}</div>'
        f'<a class="fi-lead-pick" href="{_escape_attr(trip_path(area))}" {_card_attrs("feature_lead", area["slug"])}>'
        f'<div class="fi-route">{stops}</div>'
        f'<div><h2>{escape(area["prefecture"])}・{escape(area["name"])}で{len(records)}枚めぐり</h2>'
        f'<p>歩いて{escape(entry_range(lead["entry"]))}</p>'
        '<span class="fi-button">回る順番を地図で見る</span></div></a></header>'
    )


def _trips_section(trips: list[dict], lead: dict | None, landscapes: dict[str, str]) -> str:
    groups, tabs = [], []
    for mode, label in TRIP_MODES:
        picks = [t for t in trips if t["mode"] == mode and t is not lead][:TRIPS_PER_MODE]
        if not picks:
            continue
        cards = []
        for t in picks:
            area, records = t["area"], t["records"]
            photo = next((landscapes[str(r["id"])] for r in records if str(r["id"]) in landscapes), "")
            image = (
                f'<img class="fi-photo" src="{_escape_attr(photo)}" alt="{_escape_attr(area["name"])}の風景" '
                'loading="lazy" decoding="async">'
                if photo else _lid_html(records[0], "(min-width: 760px) 240px, 45vw")
                .replace("<img ", '<img class="fi-photo fi-photo--lid" ', 1)
            )
            # 距離だけでは決まらない移動（電車1駅・船など）は手書きの案内を必ず添える
            note = f'<span>移動手段：{escape(area["mode_label"])}</span>' if area.get("mode_label") else ""
            cards.append(
                f'<a class="fi-trip" href="{_escape_attr(trip_path(area))}" {_card_attrs("feature_trip", area["slug"])}>'
                f'{image}<b>{escape(area["name"])}</b><span class="fi-count">{len(records)}枚</span>'
                f'<span>{escape(entry_range(t["entry"]))}</span>{note}</a>'
            )
        checked = "" if tabs else " checked"
        tabs.append(f'<label><input type="radio" name="trip-mode" value="{mode}"{checked}><span>{label}</span></label>')
        groups.append(f'<div class="fi-trips" data-mode="{mode}">{"".join(cards)}</div>')
    if not groups:
        return ""
    return (
        '<section class="fi-go" aria-labelledby="feature-trip-heading">'
        '<h2 id="feature-trip-heading">1日で回れる街</h2>'
        f'<fieldset class="fi-modes"><legend>移動手段</legend>{"".join(tabs)}</fieldset>{"".join(groups)}'
        f'<a class="fi-more" href="/trip/" {_card_attrs("feature_trip", "trip_index")}>ポケふた旅のエリアをすべて見る</a></section>'
    )


def _card_date(feature: dict) -> str:
    label = date_label(feature)
    return _feature_date(feature) + ("" if label == "公開" else label)


def _new_section(new: list[dict]) -> str:
    if not new:
        return ""
    lead, rows = new[0], new[1:]
    shown = lead["records"][:THUMB_LIMIT]
    lids = "".join(_lid_html(r, "(min-width: 760px) 140px, 45vw") for r in shown)
    lids_html = f'<div class="fi-lids" data-rest="{len(shown) % 3}">{lids}</div>' if lids else ""
    rows_html = "".join(
        f'<a class="fi-new-row" href="{_escape_attr(feature_path(f))}" {_card_attrs("feature_new", f["slug"])}>'
        + (_lid_html(f["records"][0], "64px") if f["records"]
           else '<span class="feature-thumb-empty" aria-hidden="true"></span>')
        + f'<span><span class="fi-new-date">{escape(_card_date(f))}</span><b>{escape(f["title"])}</b></span></a>'
        for f in rows
    )
    return (
        '<section class="fi-new" id="new" aria-labelledby="feature-new-heading">'
        '<h2 id="feature-new-heading">最近の新作</h2>'
        f'<a class="fi-new-lead" href="{_escape_attr(feature_path(lead))}" {_card_attrs("feature_new", lead["slug"])}>'
        f'<div><span class="fi-new-date">{escape(_card_date(lead))}</span><h3>{escape(lead["title"])}</h3></div>'
        f'{lids_html}</a>'
        + (f'<div class="fi-new-rows">{rows_html}</div>' if rows else "") + "</section>"
    )


def _themes_section(themes: list[dict], tagged: dict) -> str:
    cards, links = [], []
    for f in themes:
        attrs = f'href="{_escape_attr(feature_path(f))}" {_card_attrs("feature_theme", f["slug"])}'
        # 蓋を載せていない特集は絵が無いので、カードにせず下に文字のリンクで並べる
        if not f["records"]:
            links.append(f'<li><a {attrs}>{escape(f["title"])}</a></li>')
            continue
        image = _lid_html(f["records"][0], "120px").replace("<img ", '<img class="fi-photo fi-round" ', 1)
        cards.append(
            f'<a class="fi-theme fi-theme--row" {attrs}>{image}'
            f'<span><b>{escape(f["title"])}</b><span>ポケふた{len(f["records"])}枚</span></span></a>'
        )
    for key in INDEX_GALLERIES:
        meta, photos = GALLERY_FEATURES[key], feature_photos(tagged, key)
        image = f'<span class="fi-media" aria-hidden="true">{meta["media"](photos[0], 99)}</span>' if photos else ""
        count = f"<span>写真{len(photos):,}枚</span>" if photos else ""
        cards.append(
            f'<a class="fi-theme" href="{GALLERY_PATH}{key}/" {_card_attrs("feature_theme", key)}>'
            f'{image}<span><b>{escape(meta["title"])}</b>{count}</span></a>'
        )
    return (
        '<section aria-labelledby="feature-theme-heading"><h2 id="feature-theme-heading">楽しみ方から選ぶ</h2>'
        f'<div class="fi-themes">{"".join(cards)}</div>'
        + (f'<ul class="fi-theme-links">{"".join(links)}</ul>' if links else "") +
        f'<a class="fi-more" href="{GALLERY_PATH}" {_card_attrs("feature_theme", "gallery")}>写真ギャラリーの一覧</a></section>'
    )


def build_index_page(
    features: list[dict], today: date | None = None, *,
    tagged: dict | None = None, records: list[dict] | None = None,
    areas: list[dict] | None = None, durations: dict | None = None,
) -> str:
    """tagged: tagged-photos.json の中身（gallery.load_tagged_payload）。"""
    title = "ポケふた特集｜ポケふた図鑑"
    description = (
        "1日で回れる街を、歩き・バスや自転車・車から選べるポケふた（ポケモンマンホール）の特集。"
        "最近の新作、ポケモン公園、雪景色の写真と、これまでの新作を年ごとにまとめています。"
    )
    canonical = f"{BASE_URL}{FEATURES_BASE}"

    def card(feature: dict) -> str:
        records = feature["records"]
        meta = " / ".join(filter(None, [_card_date(feature), feature.get("prefecture")]))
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
    # 県のある特集は新作の記録、県の無い特集（公園・エリア8選など）は楽しみ方の欄に分ける。
    # 期間（highlight_until）中の新作が無い時期も欄を消さず、直近の新作を出す
    releases = [f for f in features if f.get("prefecture")]
    new = highlighted(releases, today) or releases[:LATEST_LIMIT]
    new_slugs = {f["slug"] for f in new}
    years: dict[str, list[dict]] = {}
    for f in releases:
        if f["slug"] not in new_slugs:
            years.setdefault(f["published"][:4], []).append(f)
    past = sum(len(items) for items in years.values())
    archive = "".join(
        f'<details class="fi-year"><summary>{year}年<span>{len(items)}件</span></summary>'
        f'<div class="feature-grid">{"".join(card(f) for f in items)}</div></details>'
        for year, items in years.items()
    )
    archive_html = (
        '<section aria-labelledby="feature-list-heading">'
        f'<h2 id="feature-list-heading">これまでの新作{past}件</h2>{archive}</section>'
        if archive else ""
    )
    installed = sum(
        r.get("status", "active") == "active" and r.get("installed") is not False for r in records or []
    )
    trips = measured_trips(records or [], areas or [], durations or {})
    # 先頭は「歩いて」と言い切るので、電車などの案内（mode_label）があるエリアは選ばない
    walks = [t for t in trips if t["mode"] == "walk" and not t["area"].get("mode_label")]
    lead = max(walks, key=lambda t: (len(t["records"]), -t["rank"]), default=None)
    total = f"全国{installed:,}枚の" if installed else "全国の"
    return _head(title, description, canonical, json_ld, with_map=False, index=True) + f"""<body>
  <main class="page">
    <nav class="breadcrumb" aria-label="パンくず">
      <a href="/">ポケふた図鑑</a><span>›</span>
      <span>特集</span>
    </nav>
    {_lead_html(lead)}
    {_trips_section(trips, lead, trip.landscape_urls(tagged or {}))}
    {_new_section(new)}
    {_themes_section([f for f in features if not f.get("prefecture")], (tagged or {}).get("features") or {})}
    {archive_html}
    <footer><a href="/summary/" {_card_attrs("data_ranking", "summary")}>{total}集計とランキングを見る</a></footer>
  </main>
{_analytics_script(FEATURES_BASE, "feature_index")}</body>
</html>
"""


def generate_all(
    records: list[dict], photos: dict[str, dict], output_dir: Path, features_dir: Path = DEFAULT_FEATURES_DIR,
    *, tagged: dict | None = None, areas: list[dict] | None = None, durations: dict | None = None,
) -> list[dict]:
    by_id = {str(r.get("id", "")): r for r in records if r.get("status", "active") == "active"}
    features = load_features(by_id, features_dir)
    for feature in features:
        out = output_dir / feature["slug"]
        out.mkdir(parents=True, exist_ok=True)
        others = [f for f in features if f["slug"] != feature["slug"]]
        (out / "index.html").write_text(build_feature_page(feature, photos, others), encoding="utf-8")
    output_dir.mkdir(parents=True, exist_ok=True)
    index = build_index_page(features, tagged=tagged, records=records, areas=areas, durations=durations)
    (output_dir / "index.html").write_text(index, encoding="utf-8")
    return features


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manholes", type=Path, default=pref.DEFAULT_MANHOLES)
    parser.add_argument("--photos", type=Path, default=pref.DEFAULT_PHOTOS)
    parser.add_argument("--features", type=Path, default=DEFAULT_FEATURES_DIR)
    parser.add_argument("--tagged", type=Path, default=DEFAULT_TAGGED)
    parser.add_argument("--areas", type=Path, default=DEFAULT_TRIP_AREAS)
    parser.add_argument("--durations", type=Path, default=DEFAULT_DURATIONS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    features = generate_all(
        load_records(args.manholes), load_photos(args.photos), args.output, args.features,
        tagged=load_tagged_payload(args.tagged), areas=load_trip_areas(args.areas),
        durations=load_durations(args.durations, args.areas),
    )
    print(f"[generate_feature_pages] wrote {len(features)} feature pages + index to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
