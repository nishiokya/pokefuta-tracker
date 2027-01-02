#!/usr/bin/env python3
"""Generate static SEO-optimized LP pages for individual Pokemon.

Creates /pokemon/{slug}/index.html for each Pokemon that appears on at least
one active pokefuta manhole.  Each page includes title, meta description,
canonical URL, OGP tags, JSON-LD (CollectionPage), a manhole list, and CTAs.
Supports 5 languages (ja/en/zh-CN/zh-TW/ko); generates language-specific pages
under dist/{lang}/pokemon/{slug}/ (Japanese goes to dist/pokemon/{slug}/).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from itertools import groupby
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).parent))
from display_names import compose_display_name, municipality_label  # noqa: E402
from site_terms import format_count  # noqa: E402
from site_names import og_site_name  # noqa: E402
from manhole_tile_image import responsive_attrs  # noqa: E402
from generate_gallery_pages import PHOTO_MEDIA_CSS, format_date_jst, plush_media  # noqa: E402

# ページ下のマンホール一覧の写真の表示幅（.manhole-list の CSS と合わせる）
MANHOLE_LIST_IMG_SIZES = "(min-width: 640px) 280px, 46vw"

try:
    from apps.scraper.prefectures import PREFECTURE_SLUGS  # noqa: E402
    from apps.scraper import rakuten_affiliate as rakuten  # noqa: E402
    from apps.scraper.features import feature_path, load_features  # noqa: E402
    from apps.scraper.pokemon_parks import load_parks  # noqa: E402
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from prefectures import PREFECTURE_SLUGS  # noqa: E402
    import rakuten_affiliate as rakuten  # noqa: E402
    from features import feature_path, load_features  # noqa: E402
    from pokemon_parks import load_parks  # noqa: E402

# ぬいぐるみを楽天ブックスで探すリンク（広告）を出すポケモンと検索語。アクセスの多いページだけ（手動更新）
PLUSH_LINKS_JSON = Path(__file__).resolve().parents[2] / "dataset" / "pokemon_plush_links.json"


def load_plush_links(path: Path = PLUSH_LINKS_JSON) -> dict[str, str]:
    """dataset/pokemon_plush_links.json の slug → 楽天ブックスの検索語。読めなければ空（リンクを出さないだけ）。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Could not read %s: %s", path, exc)
        return {}
    links = data.get("links") if isinstance(data, dict) else None
    if not isinstance(links, dict):
        return {}
    return {
        str(slug): query.strip()
        for slug, query in links.items()
        if isinstance(query, str) and query.strip()
    }


PLUSH_PHOTO_LIMIT = 12  # ポケモンのページに出す「ぬいぐるみと旅したポケふた」の最大枚数。超えたら /gallery/plush/ へ
PLUSH_GALLERY_HREF = "/gallery/plush/"


def load_plush_photos(
    path: Path, metadata: dict[str, dict],
) -> dict[str, list[dict]]:
    """docs/api/tagged-photos.json の plush_pokemon.photos → ポケモンの slug ごとの写真（投稿の新しい順）。

    ai_tags.plush_pokemon の日本語名を pokemon_metadata の names.ja で引く。load_pokemon_metadata は
    同じ names.ja のフォーム違い（アローラ等）より通常フォームを優先するので、「ロコン」は vulpix にだけ付き、
    vulpix-alola には出ない（「アローラロコン」と書かれていればそちら）。読めない・キーが無ければ空。
    """
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        photos = payload["plush_pokemon"]["photos"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    if not isinstance(photos, list):
        return {}
    by_slug: dict[str, list[dict]] = defaultdict(list)
    for photo in photos:
        tags = photo.get("ai_tags") if isinstance(photo, dict) else None
        if not isinstance(photo, dict) or not isinstance(photo.get("id"), str) or not isinstance(tags, dict):
            continue
        names = tags.get("plush_pokemon")
        if tags.get("plush_pokemon_src") not in ("human", "model") or not isinstance(names, list):
            continue
        seen: set[str] = set()
        for name in names:
            if not isinstance(name, str):
                continue
            pokemon = metadata.get(name.strip()) or metadata.get(_normalize_katakana(name.strip()))
            slug = pokemon.get("slug") if pokemon else None
            if slug and slug not in seen:
                seen.add(slug)
                by_slug[slug].append(photo)
    for photos_of_slug in by_slug.values():
        photos_of_slug.sort(key=lambda p: (str(p.get("created_at") or ""), p["id"]), reverse=True)
    return dict(by_slug)


def plush_photos_html(
    photos: list[dict],
    manholes_by_id: dict[str, dict],
    display_name: str,
    strings: dict,
    slug_js: str,
    place_of: Callable[[dict], str],
    ad_html: str = "",
) -> str:
    """「{名前}のぬいぐるみと旅したポケふた」の段。写真が無ければ空。写真は蓋と本体を切り抜いた gallery と同じ見せ方。
    ad_html（楽天のぬいぐるみの広告）は写真の一覧と「AI が見つけています」の注記のあいだに入れる。"""
    if not photos:
        return ""
    cards = ""
    for position, photo in enumerate(photos[:PLUSH_PHOTO_LIMIT], start=1):
        mid = str(photo.get("manhole_id") or "").strip()
        record = manholes_by_id.get(mid)
        place = place_of(record) if record else strings["unknown_location"]
        alt = strings["plush_photo_alt"].format(place=place, name=display_name)
        # 先頭の画像（蓋の切り抜き）に alt、ぬいぐるみの切り抜きは装飾
        media = plush_media(photo, position + 99).replace('alt=""', f'alt="{escape(alt, {chr(34): "&quot;"})}"', 1)
        # ギャラリーと同じく JST の年月日（UTC の先頭10文字だと日本の日付と1日ずれることがある）。全言語で ISO の形で出す
        date, _ = format_date_jst(photo.get("shot_at") or photo.get("created_at"))
        time_html = f"<time datetime='{escape(date)}'>{escape(date)}</time>" if date else ""
        link_open = (
            f"<a class='plush-photo-link' href='/manholes/{quote(mid)}/' "
            f"onclick=\"trackEvent('click_pokemon_plush_photo', {{surface: 'pokemon_lp', pokemon_slug: {escape(slug_js, {chr(34): '&quot;'})}, manhole_id: '{escape(mid)}', position: {position}}})\">"
            if record else "<span class='plush-photo-link'>"
        )
        link_close = "</a>" if record else "</span>"
        cards += (
            f"<li class='plush-photo-card'>{link_open}<span class='plush-photo-media'>{media}</span>"
            f"<span class='plush-photo-place'>{escape(place)}</span>{time_html}{link_close}</li>"
        )
    more = ""
    if len(photos) > PLUSH_PHOTO_LIMIT:
        more = (
            f"<a class='pref-map-link' href='{PLUSH_GALLERY_HREF}' "
            f"onclick=\"trackEvent('click_pokemon_plush_more', {{surface: 'pokemon_lp', pokemon_slug: {escape(slug_js, {chr(34): '&quot;'})}}})\">"
            f"{escape(strings['plush_photos_more'])}</a>"
        )
    return (
        "<section class='section-card plush-photos'>"
        f"<h2>{escape(strings['plush_photos_heading'].format(name=display_name))}</h2>"
        f"<ul class='plush-photo-list'>{cards}</ul>"
        f"{ad_html}<p class='plush-photo-note'>{escape(strings['plush_photos_note'])}</p>{more}"
        "</section>"
    )


PLUSH_PHOTOS_CSS = PHOTO_MEDIA_CSS + """
    .plush-photos h2 { font-size: 18px; margin-bottom: 12px; }
    .plush-photo-list { list-style: none; padding: 0; margin: 0; display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
    @media (min-width: 640px) { .plush-photo-list { grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); } }
    .plush-photo-link { display: block; color: inherit; text-decoration: none; }
    .plush-photo-media { position: relative; display: block; aspect-ratio: 1 / 1; overflow: hidden;
      border-radius: 12px; background: #efe4cc; }
    .plush-photo-place { display: block; margin-top: 6px; font-size: 13px; font-weight: 700; line-height: 1.4; }
    .plush-photo-link time { display: block; font-size: 12px; color: #666; }
    .plush-photo-note { font-size: 12px; color: #666; margin: 10px 0 0; }
"""


def hero_plush_html(
    photos: list[dict],
    manholes_by_id: dict[str, dict],
    display_name: str,
    strings: dict,
    slug_js: str,
    place_of: Callable[[dict], str],
) -> str:
    """ヒーローカードの中に出す、いちばん新しいぬいぐるみの写真1枚。写真が無ければ空。
    写真は下の「ぬいぐるみと旅したポケふた」の段と同じ切り抜き。広告はその段の中に置く。"""
    thumb = ""
    if photos:
        photo = photos[0]
        mid = str(photo.get("manhole_id") or "").strip()
        record = manholes_by_id.get(mid)
        place = place_of(record) if record else strings["unknown_location"]
        alt = strings["plush_photo_alt"].format(place=place, name=display_name)
        media = plush_media(photo, 99).replace('alt=""', f'alt="{escape(alt, {chr(34): "&quot;"})}"', 1)
        inner = f"<span class='plush-photo-media'>{media}</span><span class='poke-hero-plush-place'>{escape(place)}</span>"
        thumb = (
            f"<a class='poke-hero-plush-photo' href='/manholes/{quote(mid)}/' "
            f"onclick=\"trackEvent('click_pokemon_plush_photo', {{surface: 'pokemon_lp_hero', pokemon_slug: {escape(slug_js, {chr(34): '&quot;'})}, manhole_id: '{escape(mid)}', position: 1}})\">"
            f"{inner}</a>"
            if record else f"<span class='poke-hero-plush-photo'>{inner}</span>"
        )
    if not thumb:
        return ""
    return f"<div class='poke-hero-plush'>{thumb}</div>"


HERO_PLUSH_CSS = """
    .poke-hero-plush { display: flex; align-items: center; gap: 12px; margin: 14px 0 0; }
    .poke-hero-plush-photo { flex: 0 0 112px; display: block; color: inherit; text-decoration: none; }
    .poke-hero-plush-photo .plush-photo-media { position: relative; display: block; aspect-ratio: 1 / 1;
      overflow: hidden; border-radius: 12px; background: #efe4cc; }
    .poke-hero-plush-place { display: block; margin-top: 4px; font-size: 12px; font-weight: 700; line-height: 1.3; }
"""


def plush_link_html(display_name: str, query: str, slug_js: str) -> str:
    """「{名前}のぬいぐるみを楽天ブックスで探す」（広告）。楽天ブックスは楽天の直販で、転売・非公式品が混ざりにくい。"""
    policy = rakuten.settings("ja/pokemon/" + json.loads(slug_js))
    if not policy.get("enabled", True):
        return ""
    tracking = rakuten.attributes(policy, "pokemon_lp", "rakuten_books")
    url = rakuten.link(rakuten.books_search_url(policy.get("query", query)))
    return (
        '<aside class="rakuten-affiliate rakuten-affiliate--plush" aria-label="広告">'
        "<small>広告・楽天ブックス</small>"
        f"<p>{escape(display_name)}と一緒にポケふためぐりに</p>"
        '<div class="rakuten-affiliate-links">'
        f'<a href="{escape(url, {chr(34): "&quot;"})}" target="_blank" rel="nofollow sponsored noopener"'
        f"{tracking} onclick=\"trackEvent('pokemon_affiliate_click', {{surface: 'pokemon_lp', pokemon_slug: {escape(slug_js, {chr(34): '&quot;'})}, destination: 'rakuten_books'}})\">"
        f"{escape(display_name)}のぬいぐるみを探す</a>"
        "</div></aside>"
    )

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

BASE_URL = "https://data.pokefuta.com/"
DEFAULT_OGP_IMAGE = f"{BASE_URL}assets/ogp/pokefuta_map_ogp.png"

# Short contextual descriptions explaining regional connections.
# Keeps wording soft ("イメージ", "語感", "連想") — no unsourced assertions.
# Only shown on Japanese pages (not yet translated).
POKEMON_SEO_DESCRIPTIONS: dict[str, str] = {
    "vulpix": (
        "ロコンは北海道各地を応援するポケモンとして親しまれ、"
        "キツネを連想させる姿や雪景色との相性から"
        "北海道のイメージに合うポケモンとして話題になっています。"
        "北海道内には多数のロコンのポケふたが設置されています。"
    ),
    "vulpix-alola": (
        "アローラロコンは北海道を応援するポケモンとして知られ、"
        "北海道各地に多数のポケふたが設置されています。"
        "雪や冬景色を連想させるデザインや、キツネを思わせる姿から、"
        "北海道のイメージに合うポケモンとして選ばれています。"
    ),
    "ninetales": (
        "キュウコンはロコンの進化系として知られるポケモンです。"
        "北海道をはじめ各地のポケふたでも人気があり、"
        "その優雅な姿が地域の自然景観とも相性が良いとされています。"
    ),
    "ninetales-alola": (
        "アローラキュウコンはアローラロコンの進化系として知られるポケモンです。"
        "雪や氷をイメージした姿が北海道の風景と相性が良く、"
        "冬をテーマにしたポケふたでも人気があります。"
    ),
    "slowpoke": (
        "ヤドンは香川県を応援するポケモンとして知られています。"
        "『うどん』と『ヤドン』の語感の近さでも話題になり、"
        "香川県内ではヤドンのポケふた巡りや観光企画が人気です。"
    ),
    "lapras": (
        "ラプラスは宮城県を応援するポケモンとして知られています。"
        "海を泳ぐイメージや穏やかな雰囲気が宮城県の観光や海辺の景色とも相性が良く、"
        "県内各地にラプラスのポケふたが設置されています。"
    ),
    "geodude": (
        "イシツブテは岩手県を応援するポケモンとして知られています。"
        "『いわて』と『イシツブテ』の語感の近さでも話題となり、"
        "岩手県内ではポケふたや観光企画にも登場しています。"
    ),
    "chansey": (
        "ラッキーは福島県を応援するポケモンとして知られています。"
        "『福』を連想させるイメージから、"
        "福島県内ではラッキーのポケふたや観光企画が展開されています。"
    ),
}

# Regional form prefix mapping (pokefuta data uses these prefixes)
_FORM_PREFIX: dict[str, str] = {
    "alola": "アローラ",
    "galar": "ガラル",
    "hisui": "ヒスイ",
    "paldea": "パルデア",
}

# Per-language config: name_key maps to pokemon_metadata names keys.
LANG_CONFIGS: dict[str, dict] = {
    "ja": {
        "name_key": "ja",
        "pref_key": None,  # None = use Japanese prefecture name directly
        "html_lang": "ja",
        "og_locale": "ja_JP",
        "hreflang": "ja",
        "url_prefix": "",   # → dist/pokemon/
        "form_prefixes": _FORM_PREFIX,
        "pref_joiner": "・",
    },
    "en": {
        "name_key": "en",
        "pref_key": "en",
        "html_lang": "en",
        "og_locale": "en_US",
        "hreflang": "en",
        "url_prefix": "en/",
        "form_prefixes": {"alola": "Alolan ", "galar": "Galarian ", "hisui": "Hisuian ", "paldea": "Paldean "},
        "pref_joiner": ", ",
    },
    "zh-CN": {
        "name_key": "zh-Hans",
        "pref_key": "zh-Hans",
        "html_lang": "zh-Hans",
        "og_locale": "zh_CN",
        "hreflang": "zh-Hans",
        "url_prefix": "zh-CN/",
        "form_prefixes": {"alola": "阿罗拉", "galar": "伽勒尔", "hisui": "洗翠", "paldea": "帕底亚"},
        "pref_joiner": "、",
    },
    "zh-TW": {
        "name_key": "zh-Hant",
        "pref_key": "zh-Hant",
        "html_lang": "zh-Hant",
        "og_locale": "zh_TW",
        "hreflang": "zh-TW",
        "url_prefix": "zh-TW/",
        "form_prefixes": {"alola": "阿羅拉", "galar": "伽勒爾", "hisui": "洗翠", "paldea": "帕底亞"},
        "pref_joiner": "、",
    },
    "ko": {
        "name_key": "ko",
        "pref_key": "ko",
        "html_lang": "ko",
        "og_locale": "ko_KR",
        "hreflang": "ko",
        "url_prefix": "ko/",
        "form_prefixes": {"alola": "알로라 ", "galar": "가라르 ", "hisui": "히스이 ", "paldea": "팔데아 "},
        "pref_joiner": "・",
    },
}

# UI strings per language for LP pages.
LP_STRINGS: dict[str, dict[str, str]] = {
    "ja": {
        "title_suffix": "のポケふた一覧",
        "desc_template": "{name}が描かれた全国のポケふた（ポケモンマンホール）を地図で探せます。旅行先や現在地から近くのポケふたを見つけよう。",
        "og_title_suffix": "のポケふた一覧",
        "generation": "第{gen}世代",
        "unknown_location": "所在地不明",
        "pref_section_heading": "{pref}の{name}のポケふた",
        "pref_map_link": "{pref}の地図で見る →",
        "pref_page_link": "{pref}のポケふたをもっと見る →",
        "related_heading": "関連するポケモン",
        "plush_photos_heading": "{name}のぬいぐるみと旅したポケふた",
        "plush_photos_more": "ぬいぐるみ特集をもっと見る →",
        "plush_photo_alt": "{place}のポケふた（{name}のぬいぐるみと）",
        "plush_photos_note": "ぬいぐるみの写真は AI が見つけています。まちがいもあります。",
        "same_type_heading": "同じタイプのポケモン",
        "same_generation_heading": "同じ世代のポケモン",
        "summary_link": "ポケふた統計・一覧ハブ",
        "count_text": "全国に <strong>{count}</strong> 枚の{name}のポケふたがあります。",
        "cta": "地図で全国のポケふたを探す →",
        "breadcrumb_aria": "パンくずリスト",
        "breadcrumb_home": "ポケふた図鑑",
        "breadcrumb_pokemon": "ポケモン一覧",
        "footer": "ポケモンマンホール全国マップ",
        "summary_0pref": "{name}のポケふたは現在{count}枚確認されています。",
        "summary_1pref": "{name}のポケふたは{pref}に{count}枚設置されています。",
        "summary_few_pref": "{name}のポケふたは{prefs}の{n}都道府県、合計{count}枚設置されています。",
        "summary_many_pref": "{name}のポケふたは全国{n}都道府県・{count}枚設置されています。{top_prefs}をはじめ、各地で出会えます。",
        "summary_travel_many": "複数の都道府県を旅行しながら巡るのもおすすめです。",
        "summary_travel_few": "設置地域を訪れながら探してみてください。",
    },
    "en": {
        "title_suffix": " Poké Lids | Pokémon Manhole Map of Japan",
        "desc_template": "Find all Poké Lids (Pokéfuta) featuring {name} across Japan. Explore locations on the map from your destination or current position.",
        "og_title_suffix": " Poké Lids",
        "generation": "Generation {gen}",
        "unknown_location": "Location unknown",
        "pref_section_heading": "{name} Poké Lids in {pref}",
        "pref_map_link": "View {pref} on map →",
        "pref_page_link": "More Poké Lids in {pref} →",
        "related_heading": "Related Pokémon",
        "plush_photos_heading": "Poké Lids visited with a {name} plush",
        "plush_photos_more": "See more plush photos →",
        "plush_photo_alt": "Poké Lid at {place} with a {name} plush",
        "plush_photos_note": "Plush photos are picked out by AI, so mistakes can happen.",
        "same_type_heading": "Same Type",
        "same_generation_heading": "Same Generation",
        "summary_link": "Poké Lid Summary Hub",
        "count_text": "There are <strong>{count}</strong> {name} Poké Lids across Japan.",
        "count_text_one": "There is <strong>{count}</strong> {name} Poké Lid in Japan.",
        "cta": "Explore all Poké Lids on the map →",
        "breadcrumb_aria": "Breadcrumb",
        "breadcrumb_home": "Japan Map",
        "breadcrumb_pokemon": "Pokémon List",
        "footer": "Pokémon Manhole Map of Japan",
        "summary_0pref": "There are currently {count} {name} Poké Lids confirmed.",
        "summary_0pref_one": "There is currently {count} {name} Poké Lid confirmed.",
        "summary_1pref": "{count} {name} Poké Lids installed in {pref}.",
        "summary_1pref_one": "{count} {name} Poké Lid installed in {pref}.",
        "summary_few_pref": "{name} Poké Lids found in {n} prefectures — {prefs} — totaling {count} locations.",
        "summary_many_pref": "{name} Poké Lids spread across {n} prefectures nationwide, {count} total. Including {top_prefs} and more.",
        "summary_travel_many": "Consider visiting multiple prefectures to find them all.",
        "summary_travel_few": "Visit the installation area to find it.",
    },
    "zh-CN": {
        "title_suffix": " 宝可梦井盖 | 日本宝可梦井盖地图",
        "desc_template": "在地图上查找日本各地绘有{name}的宝可梦井盖（Pokéfuta）。从旅游目的地或当前位置寻找附近的宝可梦井盖。",
        "og_title_suffix": " 宝可梦井盖",
        "generation": "第{gen}世代",
        "unknown_location": "位置不明",
        "pref_section_heading": "{pref}的{name}宝可梦井盖",
        "pref_map_link": "在地图上查看{pref} →",
        "pref_page_link": "查看更多{pref}的宝可梦井盖 →",
        "related_heading": "相关宝可梦",
        "plush_photos_heading": "与{name}玩偶一起旅行的宝可梦井盖",
        "plush_photos_more": "查看更多玩偶照片 →",
        "plush_photo_alt": "{place}的宝可梦井盖（与{name}玩偶合影）",
        "plush_photos_note": "玩偶照片由 AI 识别，可能有误。",
        "same_type_heading": "相同属性的宝可梦",
        "same_generation_heading": "相同世代的宝可梦",
        "summary_link": "宝可梦井盖统计中心",
        "count_text": "全国共有 <strong>{count}</strong> 个{name}宝可梦井盖。",
        "cta": "在地图上查找全国宝可梦井盖 →",
        "breadcrumb_aria": "面包屑导航",
        "breadcrumb_home": "全国地图",
        "breadcrumb_pokemon": "宝可梦列表",
        "footer": "日本宝可梦井盖全国地图",
        "summary_0pref": "目前已确认{count}个{name}宝可梦井盖。",
        "summary_1pref": "{name}宝可梦井盖共{count}个，设置于{pref}。",
        "summary_few_pref": "{name}宝可梦井盖遍布{prefs}等{n}个都道府县，合计{count}个。",
        "summary_many_pref": "{name}宝可梦井盖遍布全国{n}个都道府县，共{count}个。包括{top_prefs}等地。",
        "summary_travel_many": "推荐前往多个都道府县打卡。",
        "summary_travel_few": "前往设置地点寻找吧。",
    },
    "zh-TW": {
        "title_suffix": " 寶可夢人孔蓋 | 日本寶可夢人孔蓋地圖",
        "desc_template": "在地圖上查找日本各地繪有{name}的寶可夢人孔蓋（Pokéfuta）。從旅遊目的地或所在位置尋找附近的寶可夢人孔蓋。",
        "og_title_suffix": " 寶可夢人孔蓋",
        "generation": "第{gen}世代",
        "unknown_location": "位置不明",
        "pref_section_heading": "{pref}的{name}寶可夢人孔蓋",
        "pref_map_link": "在地圖上查看{pref} →",
        "pref_page_link": "查看更多{pref}的寶可夢人孔蓋 →",
        "related_heading": "相關寶可夢",
        "plush_photos_heading": "與{name}玩偶一起旅行的寶可夢人孔蓋",
        "plush_photos_more": "查看更多玩偶照片 →",
        "plush_photo_alt": "{place}的寶可夢人孔蓋（與{name}玩偶合照）",
        "plush_photos_note": "玩偶照片由 AI 辨識，可能有誤。",
        "same_type_heading": "相同屬性的寶可夢",
        "same_generation_heading": "相同世代的寶可夢",
        "summary_link": "寶可夢人孔蓋統計中心",
        "count_text": "全國共有 <strong>{count}</strong> 個{name}寶可夢人孔蓋。",
        "cta": "在地圖上查找全國寶可夢人孔蓋 →",
        "breadcrumb_aria": "麵包屑導覽",
        "breadcrumb_home": "全國地圖",
        "breadcrumb_pokemon": "寶可夢列表",
        "footer": "日本寶可夢人孔蓋全國地圖",
        "summary_0pref": "目前已確認{count}個{name}寶可夢人孔蓋。",
        "summary_1pref": "{name}寶可夢人孔蓋共{count}個，設置於{pref}。",
        "summary_few_pref": "{name}寶可夢人孔蓋遍布{prefs}等{n}個都道府縣，合計{count}個。",
        "summary_many_pref": "{name}寶可夢人孔蓋遍布全國{n}個都道府縣，共{count}個。包括{top_prefs}等地。",
        "summary_travel_many": "推薦前往多個都道府縣打卡。",
        "summary_travel_few": "前往設置地點尋找吧。",
    },
    "ko": {
        "title_suffix": " 포케후타 | 일본 포켓몬 맨홀 지도",
        "desc_template": "일본 전국에 설치된 {name} 포케후타（포켓몬 맨홀）를 지도에서 찾아보세요. 여행지나 현재 위치에서 가까운 포케후타를 발견하세요.",
        "og_title_suffix": " 포케후타",
        "generation": "{gen}세대",
        "unknown_location": "위치 불명",
        "pref_section_heading": "{pref}의 {name} 포케후타",
        "pref_map_link": "{pref} 지도로 보기 →",
        "pref_page_link": "{pref}의 포켓몬 맨홀 더 보기 →",
        "related_heading": "관련 포켓몬",
        "plush_photos_heading": "{name} 인형과 함께 여행한 포케후타",
        "plush_photos_more": "인형 사진 더 보기 →",
        "plush_photo_alt": "{place}의 포케후타 ({name} 인형과 함께)",
        "plush_photos_note": "인형 사진은 AI가 찾아내므로 틀릴 수 있습니다.",
        "same_type_heading": "같은 타입 포켓몬",
        "same_generation_heading": "같은 세대 포켓몬",
        "summary_link": "포케후타 통계 허브",
        "count_text": "전국에 <strong>{count}</strong>개의 {name} 포케후타가 있습니다.",
        "cta": "지도에서 전국의 포케후타 찾기 →",
        "breadcrumb_aria": "이동 경로",
        "breadcrumb_home": "전국 지도",
        "breadcrumb_pokemon": "포켓몬 목록",
        "footer": "일본 포켓몬 맨홀 전국 지도",
        "summary_0pref": "현재 {name} 포케후타가 {count}개 확인되었습니다.",
        "summary_1pref": "{name} 포케후타가 {pref}에 {count}개 설치되어 있습니다.",
        "summary_few_pref": "{name} 포케후타는 {prefs} 등 {n}개 현에 합계 {count}개 설치되어 있습니다.",
        "summary_many_pref": "{name} 포케후타는 전국 {n}개 현에 {count}개 설치되어 있습니다. {top_prefs} 등 각지에서 만날 수 있습니다.",
        "summary_travel_many": "여러 현을 여행하며 방문해 보세요.",
        "summary_travel_few": "설치 지역을 방문해 찾아보세요.",
    },
}


def load_prefectures(path: Path) -> dict[str, dict[str, str]]:
    """Load prefecture name translations from prefectures.json."""
    if not path.exists():
        logger.warning(f"Prefectures file not found: {path}")
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _get_display_name(pokemon: dict, lang_config: dict) -> str:
    """Return the localized display name for a Pokémon, including form prefix."""
    names = pokemon.get("names", {})
    form = pokemon.get("form") or ""
    name_key = lang_config["name_key"]
    form_prefixes = lang_config.get("form_prefixes", {})
    prefix = form_prefixes.get(form, "")
    name = names.get(name_key) or names.get("ja", "")
    return prefix + name


def generate_ai_summary(
    name: str,
    manholes: list[dict],
    strings: dict,
    translate_pref: Callable[[str], str],
    pref_joiner: str = "・",
) -> str:
    """Return a natural-language summary describing where this Pokemon appears."""
    count = len(manholes)
    prefs_ja = sorted({m.get("prefecture") for m in manholes if m.get("prefecture")})
    prefs = [translate_pref(p) for p in prefs_ja]
    n = len(prefs)

    if n == 0:
        dist = format_count(strings, "summary_0pref", count, name=name)
    elif n == 1:
        dist = format_count(strings, "summary_1pref", count, name=name, pref=prefs[0])
    elif n <= 3:
        dist = strings["summary_few_pref"].format(
            n=n, count=count, name=name, prefs=pref_joiner.join(prefs)
        )
    else:
        dist = strings["summary_many_pref"].format(
            n=n, count=count, name=name,
            top_prefs=pref_joiner.join(prefs[:2])
        )

    travel = strings["summary_travel_many"] if n >= 3 else strings["summary_travel_few"]
    return dist + travel


def _normalize_katakana(text: str) -> str:
    """Convert hiragana to katakana for loose matching."""
    return "".join(
        chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c
        for c in text
    )


def load_pokemon_metadata(path: Path) -> dict[str, dict]:
    """Load Pokemon metadata; index by Japanese name (including regional forms)."""
    if not path.exists():
        logger.warning(f"Pokemon metadata not found: {path}")
        return {}

    data = json.loads(path.read_text(encoding="utf-8"))
    metadata: dict[str, dict] = {}

    for pokemon in data:
        if not isinstance(pokemon, dict):
            continue
        names = pokemon.get("names", {})
        ja_name = names.get("ja", "")
        form = pokemon.get("form") or ""
        if not ja_name:
            continue

        # Direct name: prefer base form (form == None) over regional variants.
        # Alolan/Galarian/Hisuian entries share the same names.ja as the base
        # Pokemon, so we must not let them overwrite the base slug.
        if ja_name not in metadata or not form:
            metadata[ja_name] = pokemon

        # Regional prefix variants: metadata stores "ロコン" for alolan vulpix,
        # but pokefuta data uses "アローラロコン"
        prefix = _FORM_PREFIX.get(form, "")
        if prefix:
            combined = prefix + ja_name
            if combined not in metadata:
                metadata[combined] = pokemon

    # Normalize katakana: handle ゴンべ (hiragana べ) → ゴンベ mismatch
    for key in list(metadata.keys()):
        normalized = _normalize_katakana(key)
        if normalized != key and normalized not in metadata:
            metadata[normalized] = metadata[key]

    logger.info(f"Loaded {len(metadata)} Pokemon name variants from metadata")
    return metadata


# Slugs whose regional-form match must be exact to avoid cross-form contamination.
# e.g. a manhole with only "アローラロコン" must not appear on /pokemon/vulpix/.
FORM_EXACT_MATCH: dict[str, str] = {
    "vulpix":          "ロコン",
    "vulpix-alola":    "アローラロコン",
    "ninetales":       "キュウコン",
    "ninetales-alola": "アローラキュウコン",
}


def pokemon_matches_manhole(slug: str, ja_name: str, manhole_pokemons: list[str]) -> bool:
    exact_name = FORM_EXACT_MATCH.get(slug)
    if exact_name:
        return exact_name in manhole_pokemons
    return ja_name in manhole_pokemons


def filter_pokemons(pokemons: list) -> list[str]:
    """Remove prefecture site link entries from the pokemons field."""
    if not isinstance(pokemons, list):
        return []
    return [
        p for p in pokemons
        if isinstance(p, str) and p.strip() and "ローカルActs" not in p
    ]


def read_manholes(path: Path) -> list[dict]:
    """Read active manhole records from NDJSON."""
    if not path.exists():
        logger.warning(f"Manhole data not found: {path}")
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r.get("status") == "active":
            records.append(r)
    return records


def build_pokemon_index(
    manholes: list[dict],
    metadata: dict[str, dict],
) -> dict[str, tuple[dict, list[dict]]]:
    """Return {slug: (pokemon_meta, [manhole, ...])} for Pokemon with >=1 pokefuta."""
    index: dict[str, tuple[dict, list[dict]]] = {}
    slug_to_meta: dict[str, dict] = {}
    ja_to_slug: dict[str, str] = {}
    seen: dict[str, set[str]] = defaultdict(set)  # slug → set of manhole IDs already added

    for ja_name, meta in metadata.items():
        slug = meta.get("slug", "")
        if slug:
            ja_to_slug[ja_name] = slug
            slug_to_meta[slug] = meta

    for manhole in manholes:
        manhole_pokemons = filter_pokemons(manhole.get("pokemons", []))
        mid = str(manhole.get("id", "")).strip()
        for ja_name in manhole_pokemons:
            # Try direct match, then katakana-normalized match
            slug = ja_to_slug.get(ja_name) or ja_to_slug.get(
                _normalize_katakana(ja_name)
            )
            if not slug:
                continue
            if not pokemon_matches_manhole(slug, ja_name, manhole_pokemons):
                continue
            if mid in seen[slug]:
                continue
            seen[slug].add(mid)
            meta = slug_to_meta[slug]
            if slug not in index:
                index[slug] = (meta, [])
            index[slug][1].append(manhole)

    return index


def build_co_featured_map(
    index: dict[str, tuple[dict, list[dict]]],
    limit: int = 8,
) -> dict[str, list[tuple[str, dict]]]:
    """Return {slug: [(slug, meta), ...]} of Pokemon drawn on the same pokefuta.

    蓋とポケモンの対応は build_pokemon_index の判定をそのまま使う（フォーム違いの扱いを二重に持たない）。
    """
    slugs_by_manhole: dict[str, list[str]] = defaultdict(list)
    for slug, (_meta, manholes) in sorted(index.items()):
        for manhole in manholes:
            slugs_by_manhole[str(manhole.get("id", "")).strip()].append(slug)

    result: dict[str, list[tuple[str, dict]]] = {}
    for slug, (_meta, manholes) in index.items():
        found: list[str] = []
        for manhole in manholes:
            for other in slugs_by_manhole[str(manhole.get("id", "")).strip()]:
                if other != slug and other not in found:
                    found.append(other)
        result[slug] = [(s, index[s][0]) for s in found[:limit]]
    return result


def _pref_short(pref: str) -> str:
    """タイトル用の短い県名（三重県→三重、北海道はそのまま）。県ページのタイトルと同じ書き方。"""
    return pref if pref == "北海道" else re.sub(r"[都府県]$", "", pref)


def _area_label(manhole: dict) -> str:
    """「神奈川県横浜市」のような県＋自治体名。自治体が無い蓋は県名だけ。"""
    pref = str(manhole.get("prefecture") or "").strip()
    muni = municipality_label(manhole) if manhole.get("city") else ""
    return pref + muni if muni and muni != pref else pref


def _place_text(manhole: dict) -> str:
    """文章中の設置場所。正本の表示名を使い、施設名の無い蓋（title が「県/市」）は県＋自治体名にする。"""
    if manhole.get("place_label"):
        return compose_display_name(manhole)
    return _area_label(manhole)


_PREF_ORDER = {pref: i for i, pref in enumerate(PREFECTURE_SLUGS)}


def _ordered_prefectures(manholes: list[dict]) -> list[str]:
    """枚数の多い順（同数は北から＝都道府県コード順）の都道府県。"""
    counts = Counter(m.get("prefecture") for m in manholes if m.get("prefecture"))
    return sorted(counts, key=lambda p: (-counts[p], _PREF_ORDER.get(p, 99), p))


def _manholes_in_prefecture_order(manholes: list[dict]) -> list[dict]:
    """タイトル・要約と同じ県の並びにそろえた蓋の列。"""
    rank = {p: i for i, p in enumerate(_ordered_prefectures(manholes))}
    return sorted(manholes, key=lambda m: rank.get(m.get("prefecture"), len(rank)))


def _ordered_municipalities(manholes: list[dict]) -> list[str]:
    counts = Counter(municipality_label(m) for m in manholes if m.get("city"))
    return sorted(counts, key=lambda c: (-counts[c], c))


def ja_page_title(name: str, manholes: list[dict]) -> str:
    """検索結果で「どこに何枚あるか」が分かる日本語タイトル。"""
    count = len(manholes)
    prefs = _ordered_prefectures(manholes)
    if count == 1:
        area = _area_label(manholes[0])
        return f"{name}のポケふたは{area}に1枚｜場所・写真・地図" if area else f"{name}のポケふた｜場所・写真・地図"
    if len(prefs) == 1:
        munis = _ordered_municipalities(manholes)
        if not munis:
            where = prefs[0]
        elif len(munis) <= 2:
            where = prefs[0] + "・".join(munis)
        else:
            where = f"{prefs[0]}{munis[0]}・{munis[1]}など"
        return f"{name}のポケふた{count}枚｜{where}の場所一覧・地図"
    if len(prefs) <= 3:
        where = "・".join(_pref_short(p) for p in prefs)
    else:
        where = f"{_pref_short(prefs[0])}・{_pref_short(prefs[1])}など{len(prefs)}都道府県"
    return f"{name}のポケふた{count}枚｜{where}の場所一覧・地図"


def pokemon_parks_for(pokemon_ja: str, manholes: list[dict], parks: list[dict]) -> list[dict]:
    """そのポケモンのポケモン公園（推しポケモンが同じ公園と、このポケモンが描かれた蓋がある公園）。開園の順。

    pokemon_ja はフォーム付きの日本語名（「アローライシツブテ」）。ポケモンの索引はリージョンフォームの蓋を
    通常のフォームにも寄せることがあるので、園内の蓋は描かれたポケモンの名前で確かめる。
    """
    ids = {str(m.get("id", "")) for m in manholes if pokemon_ja in (m.get("pokemons") or [])}
    out = [p for p in parks if p.get("pokemon") == pokemon_ja or p.get("manhole_id") in ids]
    return sorted(out, key=lambda p: (p.get("open_date", ""), p.get("id", "")))


def park_html(pokemon_ja: str, parks: list[dict], total: int) -> str:
    """ポケモンのページ（日本語）のポケモン公園の欄。公園ごとに園内のポケふたの詳細ページへ。"""
    if not parks:
        return ""
    prefs = list(dict.fromkeys(p.get("pref_name", "") for p in parks if p.get("pref_name")))
    series = list(dict.fromkeys(p.get("park_series", "") for p in parks if p.get("park_series")))
    own = [p for p in parks if p.get("pokemon") == pokemon_ja]
    if own and len(series) == 1:
        lead = f"{series[0]}は{'・'.join(prefs)}に{len(parks)}か所。どの公園にもポケふたがあります。"
    else:
        lead = f"ポケモン公園（ポケモンの遊具がある公園）の中にも、このポケモンのポケふたがあります。"
    items = "".join(
        f'<li><a href="/manholes/{quote(p["manhole_id"])}/" data-track="pokemon_park_click" '
        f'data-destination="{escape(p.get("id", ""))}">{escape(p.get("name", ""))}'
        + (f'<small>{escape(p.get("city", ""))}・{escape(p["note"].split("（")[0].split("。")[0])}</small>'
           if p.get("note") else f'<small>{escape(p.get("city", ""))}</small>')
        + "</a></li>"
        for p in parks
    )
    return (
        '<section class="poke-park"><h2>🛝 ポケモン公園</h2>'
        f"<p>{escape(lead)}ポケふたを見たあとに、子どもと遊具で遊べます。</p>"
        f"<ul>{items}</ul>"
        f'<p><a href="/features/pokemon-parks/" data-track="pokemon_park_click" data-destination="feature">'
        f"全国のポケモン公園とポケふた（{total}か所）→</a></p></section>"
    )


def access_sentence(manholes: list[dict]) -> str:
    """駅からの近さの1文（タグ station_front＝駅の中心から150m以内・near_station＝150〜500m。import_stations.py が付ける）。

    1枚しか無い蓋は、公式ページや検索の AI の概要が場所を答えてしまう（2026-12-29）。
    公式に無い「駅から歩けるか」を先に出す。駅に近い蓋が無ければ空。
    """
    front = sum(1 for m in manholes if "station_front" in (m.get("tags") or []))
    near = sum(1 for m in manholes if "near_station" in (m.get("tags") or []))
    if not front and not near:
        return ""
    if len(manholes) == 1:
        return ("駅前（最寄り駅の中心から150m以内）にあります。" if front
                else "最寄り駅から500m以内にあり、駅から歩いて行けます。")
    # near_station は150m超〜500mだけの区分なので、「500m以内」は駅前と足した数で言う（Copilot の指摘）
    total = len(manholes)
    if not near:
        return f"{total}枚のうち{front}枚は駅前（150m以内）にあります。"
    within = front + near
    if not front:
        return f"{total}枚のうち{within}枚は駅から500m以内にあります。"
    return f"{total}枚のうち{within}枚は駅から500m以内で、そのうち{front}枚は駅前（150m以内）です。"


def pokemon_trips(manholes: list[dict], trip_by_manhole: dict[str, dict], limit: int = 3) -> list[dict]:
    """そのポケモンの蓋が入っている /trip/ エリア（重複なし・枚数の多い順）。"""
    seen: dict[str, dict] = {}
    for m in manholes:
        trip = trip_by_manhole.get(str(m.get("id", "")))
        if trip and trip["path"] not in seen:
            seen[trip["path"]] = trip
    return sorted(seen.values(), key=lambda t: -t["count"])[:limit]


def load_trip_links(manholes: list[dict]) -> dict[str, dict]:
    """マンホールID → /trip/ エリア {"path", "name", "count", "time"}（時間の目安が無ければ time は空）。"""
    try:
        from apps.scraper.generate_trip_pages import trip_summaries, trips_by_manhole
        from apps.scraper.visit_durations import load_durations, load_trip_areas
    except ModuleNotFoundError as exc:
        if exc.name != "apps":
            raise
        from generate_trip_pages import trip_summaries, trips_by_manhole
        from visit_durations import load_durations, load_trip_areas
    areas, durations = load_trip_areas(), load_durations()
    # 一部の地点だけの時間（「約10〜25分（宇治川沿いの2か所）」）は全体の目安に見えるので出さない
    times = {path: time for _, path, _, time in trip_summaries(manholes, areas, durations) if "（" not in time}
    return {
        mid: {"path": t["path"], "name": t["name"], "count": t["count"], "time": times.get(t["path"], "")}
        for mid, t in trips_by_manhole(manholes, areas, durations).items()
    }


def pokemon_features(features: list[dict]) -> dict[str, list[dict]]:
    """ポケモンの slug → そのポケモンが主役の特集（特集の JSON の pokemon に書いたもの）。

    「ポケふた イーブイ」で探す人が見たいのは指宿のイーブイと進化形の9枚だが、イーブイのページには
    イーブイが描かれた2枚しか無かった（2026-12-29）。特集へのリンクで、その9枚にたどり着けるようにする。
    slug から推測しない（miyazaki-exeggcute の主役はナッシーで、タマタマではない）。
    """
    out: dict[str, list[dict]] = defaultdict(list)
    for feature in features:
        for slug in feature.get("pokemon") or []:
            if isinstance(slug, str) and slug:
                out[slug].append(feature)
    return dict(out)


def ja_page_heading(name: str, manholes: list[dict]) -> str:
    """日本語ページの h1 と og:title。title の「｜」より前と同じ言い方にそろえる。

    h1 が「◯◯のポケふた一覧」のままだと、Google が検索結果のタイトルをそれに書き換えていた
    （1枚しかない蓋でも「一覧」と出る。2026-12-29 に「ポケふた スイクン」などで確認）。
    """
    title = ja_page_title(name, manholes)
    head, _, rest = title.partition("｜")
    if len(manholes) <= 1 or not rest.endswith("の場所一覧・地図"):
        return head
    return f"{head}（{rest.removesuffix('の場所一覧・地図')}）"


def _co_featured_names(self_name_ja: str, manhole: dict) -> list[str]:
    """蓋に描かれた自分以外のポケモン。

    self_name_ja は蓋の pokemons と照合する名前（アローラキュウコンのようなすがた付き）。
    「ゴンべ／ゴンベ」の表記ゆれは build_pokemon_index と同じくカタカナにそろえて比べる。
    """
    own = _normalize_katakana(self_name_ja)
    return [p for p in filter_pokemons(manhole.get("pokemons", [])) if _normalize_katakana(p) != own]


def ja_page_description(name: str, self_name_ja: str, manholes: list[dict]) -> str:
    """設置場所と一緒に描かれたポケモンから組み立てる meta description。"""
    count = len(manholes)
    if count == 1:
        m = manholes[0]
        # 正本の表示名に県名を足す（「東大阪市 花園中央公園（松原南1）」の区別を落とさない）
        where = f"{m.get('prefecture') or ''}{_place_text(m)}" if m.get("place_label") else _area_label(m)
        text = f"{name}のポケふた（ポケモンマンホール）は{where}にあります。"
        co = _co_featured_names(self_name_ja, m)
        if co:
            text += f"{'・'.join(co)}と一緒に描かれています。"
        return text + "設置場所の地図と投稿写真を掲載しています。"
    places = [_place_text(m) for m in _manholes_in_prefecture_order(manholes)]
    shown = "、".join(places[:3]) + ("など" if count > 3 else "")
    return (
        f"{name}のポケふた（ポケモンマンホール）は全国に{count}枚。{shown}にあります。"
        "設置場所の一覧・地図と投稿写真を掲載しています。"
    )


def ja_page_summary(name: str, self_name_ja: str, manholes: list[dict]) -> str:
    """ページ冒頭の要約。決まり文句ではなく、どこにあり誰と描かれているかを書く。"""
    count = len(manholes)
    if count == 1:
        m = manholes[0]
        text = f"{name}のポケふたは全国に1枚、{_place_text(m)}にあります。"
        co = _co_featured_names(self_name_ja, m)
        if co:
            text += f"この蓋には{'・'.join(co)}も描かれています。"
        return text
    prefs = _ordered_prefectures(manholes)
    if len(prefs) == 1:
        places = [_place_text(m) for m in manholes]
        shown = "、".join(places[:4]) + ("など" if count > 4 else "")
        return f"{name}のポケふたは{prefs[0]}に{count}枚あります。設置場所は{shown}です。"
    pref_counts = Counter(m.get("prefecture") for m in manholes if m.get("prefecture"))
    more = "など" if len(prefs) > 4 else ""
    if max(pref_counts.values()) == 1:
        shown = "・".join(prefs[:4]) + more  # 各1枚なら枚数は書かない
    else:
        shown = "、".join(f"{p}{pref_counts[p]}枚" for p in prefs[:4]) + more
    return f"{name}のポケふたは全国{len(prefs)}都道府県に{count}枚あります（{shown}）。複数の地域を旅行しながら巡れます。"


# Explicit override for evolution families where family_id alone doesn't capture
# cross-form relationships (e.g. Vulpix ↔ Alolan Vulpix have different family_ids).
RELATED_POKEMON_OVERRIDES: dict[str, list[str]] = {
    "vulpix":          ["vulpix-alola", "ninetales", "ninetales-alola"],
    "vulpix-alola":    ["vulpix", "ninetales", "ninetales-alola"],
    "ninetales":       ["vulpix", "vulpix-alola", "ninetales-alola"],
    "ninetales-alola": ["vulpix", "vulpix-alola", "ninetales"],
}


def build_related_map(
    index: dict[str, tuple[dict, list[dict]]],
    metadata: dict[str, dict],
) -> dict[str, list[tuple[str, dict]]]:
    """Return {slug: [(related_slug, pokemon_meta), ...]} sharing a base evolution family."""
    slug_to_family: dict[str, str] = {}
    slug_to_poke_meta: dict[str, dict] = {}

    for _ja_name, meta in metadata.items():
        slug = meta.get("slug", "")
        fam = (meta.get("evolution") or {}).get("family_id", "")
        if slug:
            slug_to_poke_meta[slug] = meta
            if fam:
                slug_to_family[slug] = fam

    base_to_slugs: dict[str, list[str]] = defaultdict(list)
    for slug in index:
        fam = slug_to_family.get(slug, "")
        base = fam.split("-")[0] if fam else ""
        if base:
            base_to_slugs[base].append(slug)

    result: dict[str, list[tuple[str, dict]]] = {}
    for slug in index:
        fam = slug_to_family.get(slug, "")
        base = fam.split("-")[0] if fam else ""
        related = [
            (s, slug_to_poke_meta[s])
            for s in sorted(base_to_slugs.get(base, []))
            if s != slug and s in slug_to_poke_meta
        ]
        result[slug] = related

    for slug, override_slugs in RELATED_POKEMON_OVERRIDES.items():
        if slug not in index:
            continue
        existing = {s for s, _ in result.get(slug, [])}
        merged = list(result.get(slug, []))
        for related_slug in override_slugs:
            if related_slug not in index or related_slug in existing:
                continue
            if related_slug not in slug_to_poke_meta:
                continue
            merged.append((related_slug, slug_to_poke_meta[related_slug]))
            existing.add(related_slug)
        result[slug] = merged

    return result


def build_taxonomy_related_map(
    index: dict[str, tuple[dict, list[dict]]],
) -> dict[str, dict[str, list[tuple[str, dict]]]]:
    """Return same-type and same-generation related Pokemon for visible LPs."""
    type_to_slugs: dict[str, list[str]] = defaultdict(list)
    generation_to_slugs: dict[int, list[str]] = defaultdict(list)

    for slug, (meta, _manholes) in index.items():
        for type_data in meta.get("types", []):
            if isinstance(type_data, dict) and type_data.get("ja"):
                type_to_slugs[type_data["ja"]].append(slug)
        generation = meta.get("generation")
        if isinstance(generation, int):
            generation_to_slugs[generation].append(slug)

    def sort_key(slug: str) -> tuple[int, str]:
        meta, manholes = index[slug]
        name = meta.get("names", {}).get("ja", slug)
        return (-len(manholes), name)

    result: dict[str, dict[str, list[tuple[str, dict]]]] = {}
    for slug, (meta, _manholes) in index.items():
        same_type_slugs: list[str] = []
        seen = {slug}
        for type_data in meta.get("types", []):
            type_key = type_data.get("ja") if isinstance(type_data, dict) else ""
            for related_slug in sorted(type_to_slugs.get(type_key, []), key=sort_key):
                if related_slug in seen:
                    continue
                same_type_slugs.append(related_slug)
                seen.add(related_slug)
                if len(same_type_slugs) >= 8:
                    break
            if len(same_type_slugs) >= 8:
                break

        same_generation_slugs: list[str] = []
        generation = meta.get("generation")
        if isinstance(generation, int):
            for related_slug in sorted(generation_to_slugs.get(generation, []), key=sort_key):
                if related_slug == slug:
                    continue
                same_generation_slugs.append(related_slug)
                if len(same_generation_slugs) >= 8:
                    break

        result[slug] = {
            "same_type": [(s, index[s][0]) for s in same_type_slugs],
            "same_generation": [(s, index[s][0]) for s in same_generation_slugs],
        }
    return result


def _hreflang_links(slug: str) -> str:
    """Generate hreflang <link> tags for all language variants of a Pokemon page."""
    lines = []
    for lang, lc in LANG_CONFIGS.items():
        url = f"{BASE_URL}{lc['url_prefix']}pokemon/{quote(slug)}/"
        lines.append(f'  <link rel="alternate" hreflang="{lc["hreflang"]}" href="{escape(url)}">')
    # x-default points to Japanese (root)
    default_url = f"{BASE_URL}pokemon/{quote(slug)}/"
    lines.append(f'  <link rel="alternate" hreflang="x-default" href="{escape(default_url)}">')
    return "\n".join(lines)


def pick_hero_manhole(
    manholes: list[dict],
    representative_id: str,
    photos: dict,
    image_dir: Path,
) -> str:
    """ページの上と og:image に出す1枚のマンホール ID。無ければ空文字。

    人が選んだ代表（dataset/pokemon_representatives.json）を優先し、無ければ新しい公開写真。
    写真が1枚しかないポケモンはその1枚になる。photos は latest-manhole-photos.json の photos で、
    今公開されている写真だけが載る。_latest.jpeg は非公開・削除のあとも残ることがあるので、
    ファイルがあるだけでは選ばない。
    """
    candidates = []
    for m in manholes:
        mid = str(m.get("id", "")).strip()
        if mid and mid in photos and (image_dir / f"{mid}_latest.jpeg").exists():
            candidates.append(mid)
    if representative_id in candidates:
        return representative_id
    candidates.sort(key=lambda mid: (str(photos[mid].get("created_at", "")), mid), reverse=True)
    return candidates[0] if candidates else ""


def generate_html(
    slug: str,
    pokemon: dict,
    manholes: list[dict],
    related: list[tuple[str, dict]],
    taxonomy_related: dict[str, list[tuple[str, dict]]],
    image_dir: Path,
    lang: str,
    lang_config: dict,
    strings: dict,
    translate_pref: Callable[[str], str],
    seo_desc: str = "",
    co_featured: list[tuple[str, dict]] | None = None,
    hero_manhole_id: str = "",
    plush_query: str = "",
    plush_photos: list[dict] | None = None,
    manholes_by_id: dict[str, dict] | None = None,
    features: list[dict] | None = None,
    trips: list[dict] | None = None,
    parks_html: str = "",
) -> str:
    """Return complete HTML for a Pokemon LP page.

    features: そのポケモンが主役の特集（pokemon_features で選んだもの。日本語ページだけ）。

    co_featured: 同じ蓋に描かれたポケモン（日本語ページで「同じ世代」の代わりに出す）。
    """
    display_name = _get_display_name(pokemon, lang_config)
    names = pokemon.get("names", {})
    types_data = pokemon.get("types", [])
    generation = pokemon.get("generation")

    # Show type badges in the page language where available; fall back to Japanese.
    lang_type_key = lang_config["name_key"] if lang_config["name_key"] != "ja" else None
    types_display = []
    for t in types_data:
        if not isinstance(t, dict):
            continue
        label = (lang_type_key and t.get(lang_type_key)) or t.get("en") or t.get("ja", "")
        if label:
            types_display.append(label)

    url_prefix = lang_config["url_prefix"]
    canonical_url = f"{BASE_URL}{url_prefix}pokemon/{quote(slug)}/"
    map_url = f"{BASE_URL}{url_prefix}"
    pokemon_list_url = f"/{url_prefix}pokemon/" if url_prefix else "/pokemon/"
    map_href = f"/{url_prefix}" if url_prefix else "/"
    summary_href = f"/{url_prefix}summary/" if url_prefix else "/summary/"

    count = len(manholes)

    # 蓋の pokemons と照合する名前（build_pokemon_index と同じ基準。すがた違いはすがた付きの名前）
    self_name_ja = FORM_EXACT_MATCH.get(slug) or _get_display_name(pokemon, LANG_CONFIGS["ja"])
    if lang == "ja" and manholes:
        title = ja_page_title(display_name, manholes)
        description = ja_page_description(display_name, self_name_ja, manholes)
    else:
        title = display_name + strings["title_suffix"]
        description = strings["desc_template"].format(name=display_name)
    heading = (
        ja_page_heading(display_name, manholes) if lang == "ja" and manholes
        else display_name + strings["og_title_suffix"]
    )
    og_title = heading
    # 日本語版の <title> はサイト名で終える（og:title には付けない）
    head_title = f"{title}｜ポケふた図鑑" if lang == "ja" else title

    # Multilingual names line (other languages than the current one)
    other_lang_keys = ["en", "ja", "ko", "zh-Hans", "zh-Hant"]
    current_key = lang_config["name_key"]
    multilang_parts = [
        names[k] for k in other_lang_keys
        if k != current_key and names.get(k)
    ]
    # For non-ja pages, show Japanese name prominently
    if lang != "ja" and names.get("ja"):
        ja_display = _get_display_name(pokemon, LANG_CONFIGS["ja"])
        if ja_display not in multilang_parts:
            multilang_parts.insert(0, ja_display)
    multilang_html = ""
    if multilang_parts:
        multilang_html = (
            f"<p class='poke-multilang'>{escape(' / '.join(multilang_parts[:3]))}</p>"
        )

    # Type badges
    type_badges = "".join(
        f"<span class='type-badge'>{escape(t)}</span>" for t in types_display
    )
    type_html = (
        f"<div class='type-badges'>{type_badges}</div>" if type_badges else ""
    )

    gen_html = ""
    if generation:
        gen_html = f"<p class='poke-gen'>{escape(strings['generation'].format(gen=generation))}</p>"

    seo_desc_html = f"<p class='poke-seo-desc'>{escape(seo_desc)}</p>" if seo_desc else ""
    access_text = access_sentence(manholes) if lang == "ja" else ""
    access_html = f'<p class="poke-access">{escape(access_text)}</p>' if access_text else ""
    trip_html = "".join(
        f'<a class="poke-trip" href="{escape(t["path"])}" data-track="pokemon_trip_click" '
        f'data-destination="{escape(t["path"])}"><small>ポケふた旅</small>'
        f'{escape(t["name"])}のポケふた{t["count"]}枚の回り方'
        + (f'（{escape(t["time"])}）' if t.get("time") else "")
        + '</a>'
        for t in (trips or []) if lang == "ja"
    )
    feature_html = "".join(
        f'<a class="poke-feature" href="{escape(feature_path(f))}" data-track="pokemon_feature_click" '
        f'data-destination="{escape(f["slug"])}"><small>特集</small>{escape(f["title"])}</a>'
        for f in (features or [])
    )

    pref_joiner = lang_config.get("pref_joiner", "・")
    if lang == "ja" and manholes:
        ai_summary_text = ja_page_summary(display_name, self_name_ja, manholes)
    else:
        ai_summary_text = generate_ai_summary(
            display_name, manholes, strings, translate_pref, pref_joiner
        )
    ai_summary_html = f"<div class='ai-summary-box'><p>{escape(ai_summary_text)}</p></div>"

    sorted_manholes = sorted(
        manholes,
        key=lambda m: (0 if m.get("prefecture") else 1, m.get("prefecture", ""), m.get("city", "")),
    )

    # JSON-LD
    jsonld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": og_title,
        "description": description,
        "url": canonical_url,
        "inLanguage": lang_config["html_lang"],
    }
    if lang == "ja" and sorted_manholes:
        # 掲載している蓋の一覧（詳細ページは日本語のみなので ja だけに付ける）
        jsonld["mainEntity"] = {
            "@type": "ItemList",
            "numberOfItems": len(sorted_manholes),
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": i,
                    "name": f"{_place_text(m)}のポケふた",
                    "url": f"{BASE_URL}manholes/{quote(str(m.get('id', '')).strip())}/",
                }
                for i, m in enumerate(sorted_manholes, 1)
            ],
        }
    jsonld_str = json.dumps(jsonld, ensure_ascii=False, indent=2)

    breadcrumb_home = strings["breadcrumb_home"]
    breadcrumb_pokemon = strings["breadcrumb_pokemon"]
    jsonld_breadcrumb_str = json.dumps({
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": breadcrumb_home, "item": map_url},
            {"@type": "ListItem", "position": 2, "name": breadcrumb_pokemon, "item": f"{BASE_URL}{url_prefix}pokemon/"},
            {"@type": "ListItem", "position": 3, "name": display_name, "item": canonical_url},
        ],
    }, ensure_ascii=False, indent=2)

    hreflang_html = _hreflang_links(slug)

    # Manhole sections grouped by prefecture
    unknown_location = strings["unknown_location"]

    def location_of(m: dict) -> str:
        pref_ja = m.get("prefecture", "")
        city = m.get("city", "")
        pref_display = translate_pref(pref_ja) if pref_ja else ""
        if lang == "ja":
            return compose_display_name(m) or pref_display or city or unknown_location
        if pref_display and city:
            return f"{pref_display} {city}"
        return pref_display or city or m.get("title", unknown_location)

    def image_alt(m: dict) -> str:
        return f"{_place_text(m)}の{display_name}のポケふた" if lang == "ja" else display_name

    # ページの上に出す1枚（代表）。一覧は下で全部出す
    hero_html = ""
    og_image = DEFAULT_OGP_IMAGE
    hero = next((m for m in manholes if str(m.get("id", "")).strip() == hero_manhole_id), None)
    if hero_manhole_id and hero is not None:
        hero_url = f"{BASE_URL}manhole/image/{quote(hero_manhole_id)}_latest.jpeg"
        og_image = hero_url
        hero_href = f"/manholes/{quote(hero_manhole_id)}/"
        hero_html = (
            f"<figure class='poke-hero-photo'>"
            f"<a href='{hero_href}'><img src='{escape(hero_url)}' alt='{escape(image_alt(hero), {chr(39): '&#x27;'})}'"
            f" width='720' height='720' decoding='async' fetchpriority='high'></a>"
            f"<figcaption><a href='{hero_href}'>{escape(location_of(hero))}</a></figcaption>"
            f"</figure>"
        )
    hero_class = "poke-hero has-photo" if hero_html else "poke-hero"

    sections_html = ""
    for prefecture_ja, group in groupby(sorted_manholes, key=lambda m: m.get("prefecture", "")):
        prefecture_display = translate_pref(prefecture_ja) if prefecture_ja else unknown_location
        pref_h2 = strings["pref_section_heading"].format(pref=prefecture_display, name=display_name)
        cards_html = ""
        for m in group:
            mid = str(m.get("id", "")).strip()
            location = location_of(m)
            pokes = filter_pokemons(m.get("pokemons", []))
            sub = "・".join(pokes) if pokes else ""

            img_html = ""
            img_path = image_dir / f"{mid}_latest.jpeg"
            if img_path.exists():
                img_url = f"https://data.pokefuta.com/manhole/image/{mid}_latest.jpeg"
                alt = image_alt(m)
                # スマホは2列（表示幅は画面のおよそ半分）、PC は 220px 以上の列
                img_html = (
                    f"<img {responsive_attrs(img_url, MANHOLE_LIST_IMG_SIZES)}"
                    f" alt='{escape(alt, {chr(39): '&#x27;'})}'"
                    f" loading='lazy' decoding='async' width='720' height='720'>"
                )

            cards_html += (
                f"<li class='manhole-item'>"
                f"<a href='/manholes/{quote(mid)}/'>"
                + img_html
                + f"<span class='manhole-location'>{escape(location)}</span>"
                + (f"<span class='manhole-poke'>{escape(sub)}</span>" if sub else "")
                + f"</a></li>"
            )

        pref_map_link = ""
        if prefecture_ja:
            # 県ごとの導線は、その県のために作られた /prefectures/[slug]/ を優先する
            # （詳細ページの pref_url・summary の _prefecture_href() と同じ規約）。
            # 県ページは ja のみ生成されるため、他言語は多言語対応済みの地図へ送る。
            pref_slug = PREFECTURE_SLUGS.get(prefecture_ja, "") if not url_prefix else ""
            if pref_slug:
                pref_href = f"/prefectures/{quote(pref_slug)}/"
                link_text = strings["pref_page_link"].format(pref=prefecture_display)
            else:
                pref_href = f"{map_href}?pref={quote(prefecture_ja)}"
                link_text = strings["pref_map_link"].format(pref=prefecture_display)
            pref_map_link = (
                f"<a class='pref-map-link' href='{escape(pref_href)}'>"
                f"{escape(link_text)}</a>"
            )
        sections_html += (
            f"<section class='pref-section'>"
            f"<h2>{escape(pref_h2)}</h2>"
            f"{pref_map_link}"
            f"<ul class='manhole-list'>{cards_html}</ul>"
            f"</section>"
        )

    def related_links_html(related_items: list[tuple[str, dict]]) -> str:
        return "".join(
            f"<li><a href='/{url_prefix}pokemon/{quote(s)}/'>"
            f"{escape(_get_display_name(meta, lang_config))}</a></li>"
            for s, meta in related_items
        )

    related_blocks: list[str] = []
    if related:
        related_blocks.append(
            f"<section>"
            f"<h2>{escape(strings['related_heading'])}</h2>"
            f"<ul class='related-list'>{related_links_html(related)}</ul>"
            f"</section>"
        )
    if lang == "ja" and co_featured:
        # 「同じ世代」はどのページも同じ顔ぶれになるので、実際に同じ蓋に描かれたポケモンを出す
        related_blocks.append(
            f"<section>"
            f"<h2>{escape(display_name)}と一緒に描かれているポケモン</h2>"
            f"<ul class='related-list'>{related_links_html(co_featured)}</ul>"
            f"</section>"
        )
    same_type = taxonomy_related.get("same_type", []) if taxonomy_related else []
    if same_type:
        related_blocks.append(
            f"<section>"
            f"<h2>{escape(strings['same_type_heading'])}</h2>"
            f"<ul class='related-list'>{related_links_html(same_type)}</ul>"
            f"</section>"
        )
    same_generation = taxonomy_related.get("same_generation", []) if taxonomy_related else []
    if same_generation and not (lang == "ja" and co_featured):
        related_blocks.append(
            f"<section>"
            f"<h2>{escape(strings['same_generation_heading'])}</h2>"
            f"<ul class='related-list'>{related_links_html(same_generation)}</ul>"
            f"</section>"
        )
    related_html = ""
    if related_blocks:
        related_html = (
            f"<div class='section-card related-section'>"
            f"{''.join(related_blocks)}"
            f"</div>"
        )

    count_text_html = format_count(strings, "count_text", count, name=escape(display_name))
    cta_text = strings["cta"]
    footer_text = strings["footer"]
    breadcrumb_aria = strings["breadcrumb_aria"]

    slug_js = json.dumps(slug)
    # ぬいぐるみのリンク（広告）は日本語のページだけ。楽天ブックスは日本向けのため
    plush_html = plush_link_html(display_name, plush_query, slug_js) if plush_query and lang == "ja" else ""
    plush_css = rakuten.CSS if plush_html else ""
    # ぬいぐるみと一緒に撮られた写真（全言語。写真がある日だけ）。楽天のリンク（広告）はこの段の中に入れる
    plush_photos_block = plush_photos_html(
        plush_photos or [], manholes_by_id or {}, display_name, strings, slug_js, location_of, plush_html,
    )
    if plush_photos_block:
        plush_css = PLUSH_PHOTOS_CSS + plush_css
        plush_html = ""  # 段の中に入ったので下に重ねて出さない
    # ヒーローカードには、いちばん新しいぬいぐるみの写真1枚
    hero_plush = hero_plush_html(
        plush_photos or [], manholes_by_id or {}, display_name, strings, slug_js, location_of,
    )
    if hero_plush:
        plush_css += HERO_PLUSH_CSS

    return f"""<!doctype html>
<html lang="{lang_config['html_lang']}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(head_title)}</title>
  <meta name="description" content="{escape(description)}">
  <meta name="robots" content="index,follow,max-image-preview:large">
  <link rel="canonical" href="{escape(canonical_url)}">
{hreflang_html}

  <meta property="og:type" content="website">
  <meta property="og:locale" content="{lang_config['og_locale']}">
  {og_site_name(lang_config['og_locale'])}
  <meta property="og:title" content="{escape(og_title)}">
  <meta property="og:description" content="{escape(description)}">
  <meta property="og:url" content="{escape(canonical_url)}">
  <meta property="og:image" content="{escape(og_image)}">

  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{escape(og_title)}">
  <meta name="twitter:description" content="{escape(description)}">
  <meta name="twitter:image" content="{escape(og_image)}">

  <script type="application/ld+json">
{jsonld_str}
  </script>
  <script type="application/ld+json">
{jsonld_breadcrumb_str}
  </script>

  <!-- Google Analytics -->
  <script src="/assets/analytics.js?v=20261018a"></script>
  <script>
    window.PokefutaAnalytics.init({{
      'page_path': '/{url_prefix}pokemon/' + {slug_js} + '/',
      site_type: 'map',
      page_type: 'pokemon_lp',
    }});
    gtag('event', 'view_pokemon_lp', {{
      surface: 'pokemon_lp',
      pokemon_slug: {slug_js},
      manhole_count: {count},
      lang: '{lang}'
    }});
    // data-track の付いたリンク（主役の特集へのリンク pokemon_feature_click）のクリックを送る
    window.PokefutaAnalytics.bindClickTracking({{
      event_category: 'pokemon_engagement',
      surface: 'pokemon_lp',
      pokemon_slug: {slug_js}
    }});
  </script>

  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      line-height: 1.6;
      color: #333;
      background: #fff8ec;
      /* ⚠️ padding-top を入れないこと。inject_site_header.py が入れる全幅ヘッダーが
         そのぶん下へ押し出され、ヘッダーの上にページ背景の帯が出る。
         本文の上余白は .container の margin-top で取る */
      padding: 0 16px 16px;
    }}
    .container {{
      max-width: var(--page-max-wide, 1120px);
      margin: 16px auto 0;
      background: white;
      border-radius: 12px;
      padding: 20px;
      box-shadow: 0 4px 16px rgba(0,0,0,0.08);
    }}
    .poke-hero {{
      margin-bottom: 24px;
    }}
    .poke-hero-photo {{
      margin: 14px 0 0;
      max-width: 360px;
    }}
    .poke-hero-photo img {{
      display: block;
      width: 100%;
      height: auto;
      aspect-ratio: 1;
      border-radius: 12px;
      object-fit: cover;
    }}
    .poke-hero-photo figcaption {{
      margin-top: 6px;
      font-size: 13px;
      color: #555;
    }}
    .poke-hero-photo figcaption a {{
      color: inherit;
    }}
    /* PC は本文が --page-max-wide まで広がるので、代表写真を右の列に置き、
       見出し・説明文は左の列で行長を抑える。代表写真が無いページ
       （pick_hero_manhole() が None）は空の列を作らないよう1カラムのまま */
    @media (min-width: 1024px) {{
      .poke-hero.has-photo {{
        display: grid;
        grid-template-columns: minmax(0, 1fr) 360px;
        column-gap: 32px;
        align-items: start;
      }}
      .poke-hero.has-photo > * {{
        grid-column: 1;
      }}
      .poke-hero.has-photo > .poke-hero-photo {{
        grid-column: 2;
        grid-row: 1 / span 8;
        margin: 0;
      }}
    }}
    .poke-access {{ margin: 10px 0 0; font-size: .92rem; font-weight: 700; color: #176f68; }}
    .poke-access::before {{ content: "🚃 "; }}
    .poke-park {{ margin: 12px 0 0; padding: 12px 14px; border-radius: 12px; background: #fff3f6; }}
    .poke-park h2 {{ margin: 0 0 4px; font-size: 1rem; }}
    .poke-park p {{ margin: 4px 0; font-size: .92rem; }}
    .poke-park ul {{ list-style: none; margin: 6px 0; padding: 0; display: grid; gap: 6px; }}
    .poke-park li a {{ display: block; padding: 8px 10px; border-radius: 10px; background: #fff;
      color: inherit; font-weight: 800; text-decoration: none; }}
    .poke-park li small {{ display: block; font-weight: 400; color: #6b6158; font-size: .8rem; }}
    .poke-trip {{ display: block; margin: 8px 0 0; padding: 10px 12px; border-radius: 12px;
      background: #e8f5f2; color: inherit; font-weight: 800; text-decoration: none; }}
    .poke-trip small {{ display: inline-block; margin-right: 6px; padding: 1px 6px; border-radius: 6px;
      background: #176f68; color: white; font-size: .72rem; vertical-align: 1px; }}
    .poke-feature {{ display: block; margin: 10px 0 0; padding: 10px 12px; border-radius: 12px;
      background: #fff6dc; color: inherit; font-weight: 800; text-decoration: none; }}
    .poke-feature small {{ display: inline-block; margin-right: 6px; padding: 1px 6px; border-radius: 6px;
      background: #6b3898; color: white; font-size: .72rem; vertical-align: 1px; }}
    .poke-seo-desc {{
      font-size: 14px;
      color: #555;
      line-height: 1.7;
      margin-top: 12px;
      padding: 12px 14px;
      background: #f5f0ff;
      border-left: 3px solid #6F55A3;
      border-radius: 0 6px 6px 0;
    }}
    .ai-summary-box {{
      margin-top: 12px;
      padding: 12px 14px;
      background: #f0faf9;
      border-left: 3px solid #176f68;
      border-radius: 0 6px 6px 0;
      font-size: 14px;
      color: #2d5c58;
      line-height: 1.75;
    }}
    .pref-map-link {{
      display: inline-block;
      font-size: 12px;
      color: #6F55A3;
      text-decoration: none;
      margin-bottom: 8px;
      font-weight: bold;
    }}
    .pref-map-link:hover {{ text-decoration: underline; }}
    h1 {{
      font-size: 26px;
      font-weight: bold;
      color: #1a1a1a;
      margin-bottom: 8px;
    }}
    .poke-multilang {{
      color: #666;
      font-size: 14px;
      margin-bottom: 8px;
    }}
    .type-badges {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-bottom: 6px;
    }}
    .type-badge {{
      background: #6F55A3;
      color: white;
      font-size: 12px;
      padding: 2px 10px;
      border-radius: 12px;
      font-weight: bold;
    }}
    .poke-gen {{
      font-size: 13px;
      color: #888;
    }}
    .section-card {{
      margin-top: 24px;
      padding: 16px;
      background: #fafafa;
      border-radius: 8px;
      border: 1px solid #e8e8e8;
    }}
    .count-text {{
      font-size: 15px;
      color: #555;
      margin-bottom: 16px;
    }}
    .pref-section {{
      margin-bottom: 20px;
    }}
    .pref-section h2 {{
      font-size: 16px;
      font-weight: bold;
      color: #1a1a1a;
      margin-bottom: 10px;
      padding-bottom: 6px;
      border-bottom: 2px solid #e0e0e0;
    }}
    .manhole-list {{
      list-style: none;
      display: grid;
      /* スマホは2列で写真をたくさん並べる。PC は 220px 以上の列 */
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 8px;
    }}
    @media (min-width: 640px) {{
      .manhole-list {{ grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); }}
    }}
    .manhole-item a {{
      display: block;
      background: white;
      border: 1px solid #ddd;
      border-radius: 8px;
      padding: 8px 10px;
      text-decoration: none;
      color: #333;
      transition: border-color 0.15s, box-shadow 0.15s;
      overflow: hidden;
      height: 100%;
    }}
    .manhole-item a:hover {{
      border-color: #6F55A3;
      box-shadow: 0 2px 8px rgba(111,85,163,0.15);
    }}
    .manhole-item a img {{
      display: block;
      width: calc(100% + 20px);
      max-width: none;
      margin: -8px -10px 6px;
      height: auto;
      aspect-ratio: 1 / 1;
      object-fit: cover;
    }}
    .manhole-location {{
      display: block;
      font-size: 13px;
      line-height: 1.35;
      font-weight: bold;
      color: #1a1a1a;
    }}
    .manhole-poke {{
      display: block;
      font-size: 12px;
      color: #888;
      margin-top: 2px;
    }}
    .related-section h2 {{
      font-size: 16px;
      font-weight: bold;
      color: #1a1a1a;
      margin-bottom: 10px;
      padding-bottom: 6px;
      border-bottom: 2px solid #e0e0e0;
    }}
    .related-list {{
      list-style: none;
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }}
    .related-list a {{
      display: inline-block;
      padding: 4px 14px;
      background: #f0ebfa;
      color: #6F55A3;
      border-radius: 16px;
      text-decoration: none;
      font-size: 14px;
      font-weight: bold;
    }}
    .related-list a:hover {{ background: #e0d8f5; }}
    .back-links {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 14px;
    }}
    .back-links a {{
      display: inline-block;
      padding: 6px 12px;
      border: 1px solid #d8ccf0;
      border-radius: 999px;
      color: #6F55A3;
      text-decoration: none;
      font-size: 13px;
      font-weight: bold;
      background: #fbf9ff;
    }}
    .back-links a:hover {{ background: #f0ebfa; }}
    .cta-map {{
      display: block;
      background: #6F55A3;
      color: white;
      text-align: center;
      padding: 16px 24px;
      border-radius: 8px;
      text-decoration: none;
      font-size: 17px;
      font-weight: bold;
      margin-top: 24px;
      transition: background 0.2s;
    }}
    .cta-map:hover {{ background: #5a4480; }}
    footer {{
      margin-top: 32px;
      text-align: center;
      font-size: 13px;
      color: #aaa;
    }}
    footer a {{ color: #6F55A3; text-decoration: none; }}
    .breadcrumb {{ font-size: 13px; color: #888; margin-bottom: 14px; }}
    .breadcrumb ol {{ list-style: none; display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }}
    .breadcrumb li + li::before {{ content: "›"; margin-right: 4px; color: #ccc; }}
    .breadcrumb a {{ color: #6F55A3; text-decoration: none; }}
    .breadcrumb a:hover {{ text-decoration: underline; }}
{plush_css}  </style>
</head>
<body>
<div class="container">
  <nav aria-label="{escape(breadcrumb_aria)}" class="breadcrumb">
    <ol>
      <li><a href="{escape(map_href)}">{escape(breadcrumb_home)}</a></li>
      <li><a href="{escape(pokemon_list_url)}">{escape(breadcrumb_pokemon)}</a></li>
      <li aria-current="page">{escape(display_name)}</li>
    </ol>
  </nav>

  <div class="{hero_class}">
    <h1>{escape(heading)}</h1>
    {multilang_html}
    {type_html}
    {gen_html}
    {hero_html}
    {hero_plush}
    {seo_desc_html}
    {feature_html}
    {access_html}
    {trip_html}
    {parks_html}
    {ai_summary_html}
    <div class="back-links">
      <a href="{escape(pokemon_list_url)}">{escape(breadcrumb_pokemon)}</a>
      <a href="{escape(summary_href)}">{escape(strings["summary_link"])}</a>
      <a href="{escape(map_href)}">{escape(breadcrumb_home)}</a>
    </div>
  </div>

  <div class="section-card">
    <p class="count-text">{count_text_html}</p>
    {sections_html}
  </div>

  {plush_photos_block}

  {plush_html}

  {related_html}

  <a href="{escape(map_url)}" class="cta-map"
     onclick="trackEvent('click_map_cta', {{surface: 'pokemon_lp', pokemon_slug: {slug_js}}})">
    {escape(cta_text)}
  </a>

  <footer class="page-credit">
    <p><a href="{escape(BASE_URL)}">data.pokefuta.com</a> &mdash; {escape(footer_text)}</p>
  </footer>
</div>
</body>
</html>"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manholes", default="docs/pokefuta.ndjson",
        help="Path to pokefuta NDJSON",
    )
    parser.add_argument(
        "--pokemon", default="docs/pokemon_metadata.json",
        help="Path to pokemon_metadata.json",
    )
    parser.add_argument(
        "--images", default="dataset/manhole/image",
        help="Directory containing {id}_latest.jpeg files",
    )
    parser.add_argument(
        "--photos", default="docs/latest-manhole-photos.json",
        help="今公開されている写真（ページの上の1枚は、ここに載っている写真から選ぶ）",
    )
    parser.add_argument(
        "--tagged", default="docs/api/tagged-photos.json",
        help="ぬいぐるみのポケモン名が付いた写真（plush_pokemon.photos）。ポケモンのページの「ぬいぐるみと旅したポケふた」",
    )
    parser.add_argument(
        "--representatives", default="dataset/pokemon_representatives.json",
        help="ポケモンごとの代表のマンホール（ページの上の1枚と og:image に使う）",
    )
    parser.add_argument(
        "--output-root", default="dist",
        help="Root output directory (default: dist). Pokemon pages go to {output-root}/pokemon/ for ja and {output-root}/{lang}/pokemon/ for other languages.",
    )
    parser.add_argument(
        "--langs", nargs="*", default=list(LANG_CONFIGS.keys()),
        help="Languages to generate (default: all). Example: --langs ja en ko",
    )
    parser.add_argument(
        "--prefectures", default="apps/web/i18n/prefectures.json",
        help="Path to prefectures.json for prefecture name translations",
    )
    args = parser.parse_args()

    metadata = load_pokemon_metadata(Path(args.pokemon))
    if not metadata:
        logger.error("No Pokemon metadata loaded — aborting")
        return 1

    manholes = read_manholes(Path(args.manholes))
    if not manholes:
        logger.error("No manhole records loaded — aborting")
        return 1

    pref_data = load_prefectures(Path(args.prefectures))

    index = build_pokemon_index(manholes, metadata)
    logger.info(f"Pokemon with pokefuta: {len(index)}")

    related_map = build_related_map(index, metadata)
    taxonomy_related_map = build_taxonomy_related_map(index)
    co_featured_map = build_co_featured_map(index)
    image_dir = Path(args.images)
    output_root = Path(args.output_root)
    try:
        photos = json.loads(Path(args.photos).read_text(encoding="utf-8")).get("photos", {})
    except (OSError, json.JSONDecodeError, AttributeError):
        logger.warning(f"Photos not loaded: {args.photos}")
        photos = {}
    if not isinstance(photos, dict):
        photos = {}
    # generate_pokemon_index_page はこのファイルを読み込むので、循環しないようここで読む
    try:
        from apps.scraper.generate_pokemon_index_page import load_representatives
    except ModuleNotFoundError as exc:
        if exc.name != "apps":
            raise
        from generate_pokemon_index_page import load_representatives
    representatives = load_representatives(Path(args.representatives), metadata)
    plush_links = load_plush_links()
    plush_photos = load_plush_photos(Path(args.tagged), metadata)
    manholes_by_id = {str(m.get("id", "")).strip(): m for m in manholes}
    features_by_pokemon = pokemon_features(load_features(manholes_by_id))
    trip_by_manhole = load_trip_links(manholes)
    parks = load_parks()
    logger.info(f"Plush photos: {sum(len(v) for v in plush_photos.values())} on {len(plush_photos)} pokemon")
    hero_ids = {
        slug: pick_hero_manhole(poke_manholes, representatives.get(slug, ""), photos, image_dir)
        for slug, (_, poke_manholes) in index.items()
    }
    logger.info(f"Hero photos: {sum(1 for v in hero_ids.values() if v)} / {len(hero_ids)} "
                f"(representatives {len(representatives)})")

    langs_to_build = [la for la in args.langs if la in LANG_CONFIGS]
    if not langs_to_build:
        logger.error(f"No valid languages specified. Choose from: {list(LANG_CONFIGS.keys())}")
        return 1

    for lang in langs_to_build:
        lc = LANG_CONFIGS[lang]
        strings = LP_STRINGS[lang]
        pref_key = lc["pref_key"]

        if pref_key is None:
            def translate_pref(ja: str, _key: str = "") -> str:
                return ja
        else:
            def translate_pref(ja: str, _key: str = pref_key) -> str:
                return pref_data.get(ja, {}).get(_key, ja)

        url_prefix = lc["url_prefix"]
        if url_prefix:
            pokemon_dir = output_root / url_prefix.rstrip("/") / "pokemon"
        else:
            pokemon_dir = output_root / "pokemon"

        generated = 0
        for slug, (pokemon, poke_manholes) in sorted(index.items()):
            out_dir = pokemon_dir / slug
            out_dir.mkdir(parents=True, exist_ok=True)
            html = generate_html(
                slug=slug,
                pokemon=pokemon,
                manholes=poke_manholes,
                related=related_map.get(slug, []),
                taxonomy_related=taxonomy_related_map.get(slug, {}),
                image_dir=image_dir,
                lang=lang,
                lang_config=lc,
                strings=strings,
                translate_pref=translate_pref,
                seo_desc=POKEMON_SEO_DESCRIPTIONS.get(slug, "") if lang == "ja" else "",
                co_featured=co_featured_map.get(slug, []),
                hero_manhole_id=hero_ids.get(slug, ""),
                plush_query=plush_links.get(slug, "") if lang == "ja" else "",
                plush_photos=plush_photos.get(slug, []),
                manholes_by_id=manholes_by_id,
                features=features_by_pokemon.get(slug, []) if lang == "ja" else [],
                trips=pokemon_trips(poke_manholes, trip_by_manhole) if lang == "ja" else [],
                parks_html=park_html(
                    _get_display_name(pokemon, LANG_CONFIGS["ja"]),
                    pokemon_parks_for(_get_display_name(pokemon, LANG_CONFIGS["ja"]), poke_manholes, parks),
                    len(parks),
                ) if lang == "ja" else "",
            )
            (out_dir / "index.html").write_text(html, encoding="utf-8")
            generated += 1

        logger.info(f"[{lang}] wrote {generated} pages to {pokemon_dir}/")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
