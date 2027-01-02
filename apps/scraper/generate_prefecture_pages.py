#!/usr/bin/env python3
"""Generate static Japanese landing pages for all 47 prefectures."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlparse
from xml.sax.saxutils import escape

try:
    from apps.scraper.site_names import og_site_name
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from site_names import og_site_name

try:
    from apps.scraper.zukan_cards import CARD_CSS, card_image, card_open
    from apps.scraper import rakuten_affiliate as rakuten
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from zukan_cards import CARD_CSS, card_image, card_open
    import rakuten_affiliate as rakuten

try:
    from apps.scraper import pokemon_parks
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    import pokemon_parks

try:
    from apps.scraper.visit_durations import (
        DEFAULT_DURATIONS, duration_html, duration_range, find_entry, load_durations,
    )
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from visit_durations import (
        DEFAULT_DURATIONS, duration_html, duration_range, find_entry, load_durations,
    )

try:
    from apps.scraper.manhole_tile_image import map_tile_url, responsive_attrs, small_image_url, tile_image_url
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from manhole_tile_image import map_tile_url, responsive_attrs, small_image_url, tile_image_url

try:
    from apps.scraper.photo_caption import poster_profile_url
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from photo_caption import poster_profile_url

try:
    from apps.scraper.display_names import compose_display_name, municipality_label
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from display_names import compose_display_name, municipality_label

try:
    from apps.scraper.prefecture_completion import build_completion, verify_known_empty
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from prefecture_completion import build_completion, verify_known_empty

try:
    from apps.scraper.municipalities import (
        PrefectureCoverage,
        complete_prefectures,
        coverage_name,
        page_paths as municipality_page_paths,
        prefecture_coverage,
    )
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from municipalities import (
        PrefectureCoverage,
        complete_prefectures,
        coverage_name,
        page_paths as municipality_page_paths,
        prefecture_coverage,
    )

try:
    from apps.scraper.prefectures import (
        PREFECTURES,
        PREFECTURE_ORDER,
        PREFECTURE_SLUGS,
        REGIONS,
        select_full_coverage_pokemon,
    )
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from prefectures import (
        PREFECTURES,
        PREFECTURE_ORDER,
        PREFECTURE_SLUGS,
        REGIONS,
        select_full_coverage_pokemon,
    )

try:
    from apps.scraper.manhole_records import (
        load_records,
        load_photos,
        normalize_katakana,
        load_pokemon_slugs,
        clean_pokemons,
        manhole_name,
        distance_km,
        guide_stop_name,
        google_maps_url,
        geo_label,
    )
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from manhole_records import (
        load_records,
        load_photos,
        normalize_katakana,
        load_pokemon_slugs,
        clean_pokemons,
        manhole_name,
        distance_km,
        guide_stop_name,
        google_maps_url,
        geo_label,
    )

try:
    from apps.scraper.provisional_manholes import load_wanted, wanted_places
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from provisional_manholes import load_wanted, wanted_places

try:
    from apps.scraper.page_html import (
        BASE_URL,
        OG_IMAGE,
        escape_attr,
        json_for_script,
        hreflang_links,
        campaign_params,
        upload_url,
    )
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from page_html import (
        BASE_URL,
        OG_IMAGE,
        escape_attr,
        json_for_script,
        hreflang_links,
        campaign_params,
        upload_url,
    )

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANHOLES = ROOT / "docs" / "pokefuta.ndjson"
DEFAULT_POKEMON = ROOT / "docs" / "pokemon_metadata.json"
DEFAULT_PHOTOS = ROOT / "docs" / "latest-manhole-photos.json"
DEFAULT_TRIVIA = ROOT / "dataset" / "prefecture_trivia.json"
DEFAULT_EVENTS = ROOT / "dataset" / "prefecture_events.json"
DEFAULT_GUIDES = ROOT / "dataset" / "prefecture_visit_guides.json"
# 公式（ポケモンローカルActs）の推しポケモン。/prefectures/ の「47都道府県の
# ご当地ポケモン一覧」に出す。公式ページで確かめたものだけ載せる（手動更新）
DEFAULT_OSHI = ROOT / "dataset" / "prefecture_oshi_pokemon.json"
JST = timezone(timedelta(hours=9))
# 現地写真の欄に並べる上限（4列×2段）。4枚だと写真が5〜8枚ある県で掲載率 100% なのに
# 1枚も2枚も欠けて見えた。全件はすぐ下の一覧にあるので、それ以上は重ねて出さない。
PHOTO_SHOWCASE_LIMIT = 8
# ヒーローに出す蓋の写真の上限（PC は2×2、スマホは横一列）
HERO_PHOTO_LIMIT = 4
# 写真館に投稿されたデザインマンホール（ポケふた以外のご当地蓋）。県ページから写真館の投稿へ送る
DEFAULT_DESIGN_MANHOLES = ROOT / "docs" / "design_manholes.ndjson"
DESIGN_SHOWCASE_LIMIT = 8
DESIGN_STUDIO_LIST_URL = "https://pokefuta.com/design-manholes"
DESIGN_STUDIO_HOST = "pokefuta.com"
# 写真館のタグ別一覧（/design-manholes/tags/<slug>）。slug は manhole_groups.json の台帳で英小文字・数字・ハイフンだけ
DESIGN_STUDIO_TAG_URL = "https://pokefuta.com/design-manholes/tags/"
DESIGN_CARD_TAG_LIMIT = 2
DEFAULT_OUTPUT = ROOT / "dist" / "prefectures"
# 公開時は一度に一面だけ。停止もこの値を off にして再生成する。
PREFECTURE_EXPERIMENT = "off"  # off / index / detail
DETAIL_EXPERIMENT_END = datetime(2027, 1, 22, tzinfo=JST)


def active_experiment(now: datetime) -> str:
    if PREFECTURE_EXPERIMENT == "detail" and now >= DETAIL_EXPERIMENT_END:
        return "off"
    return PREFECTURE_EXPERIMENT

PREFECTURE_SEO: dict[str, dict[str, str]] = {
    "千葉県": {
        "search_name": "千葉",
        "title": "千葉のポケふた{count}枚はどこ？香取市・佐原の場所一覧と地図",
        "h1": "千葉（千葉県）のポケふた{count}枚",
        "description": (
            "千葉県のポケふた{count}枚を一覧と地図で紹介。香取市・佐原の設置場所、"
            "現地写真、佐原駅から徒歩で巡る際の起点や車での回り方を確認できます。"
        ),
    },
    "北海道": {
        "search_name": "北海道",
        "title": "北海道のポケふた最新{count}枚｜設置場所一覧・マップ",
        "h1": "北海道のポケふた最新{count}枚",
        "description": (
            "北海道にあるポケふた最新{count}枚を、市町村別の設置場所一覧と地図で紹介します。"
            "登場ポケモン、現地写真、各マンホールへの行き方も確認できます。"
        ),
    },
    "京都府": {
        "search_name": "京都",
        "title": "京都のポケふた{count}枚はどこ？京都市・宇治市の場所一覧・地図",
        "h1": "京都（京都府）のポケふた{count}枚",
        "description": (
            "京都府にあるポケふた{count}枚はどこ？京都市・宇治市の設置場所を、"
            "市別の一覧と地図、現地写真、登場ポケモンとあわせて紹介します。"
        ),
    },
    "山形県": {
        "search_name": "山形",
        "title": "山形のポケふた{count}枚｜山形市・寒河江・鶴岡などの場所一覧・地図",
        "h1": "山形（山形県）のポケふた{count}枚",
        "description": (
            "山形県のポケふた{count}枚を一覧と地図で紹介。山形駅前・寒河江・大蔵村・小国町・"
            "鶴岡市の設置場所を村山・最上・置賜・庄内の地域別に、現地写真とあわせて確認できます。"
        ),
    },
    "長崎県": {
        "search_name": "長崎",
        "title": "長崎のポケふた{count}枚｜デンリュウの設置場所一覧・地図",
        "h1": "長崎（長崎県）のポケふた{count}枚",
        "description": (
            # 「長崎 ポケふた 場所／地図／回り方」で探されるので、その語から書き出す。
            "長崎のポケふた{count}枚の場所を地図と一覧で。長崎市・大村・諫早・島原・佐世保の"
            "本土と、壱岐・対馬・五島の離島に分けて、回り方を地域別に確認できます。"
        ),
    },
    "大阪府": {
        "search_name": "大阪",
        "title": "大阪のポケふた{count}枚はどこ？東大阪市の場所一覧・地図",
        "h1": "大阪（大阪府）のポケふた{count}枚",
        "description": (
            "大阪府にあるポケふた{count}枚はどこ？東大阪市の設置場所を、"
            "一覧と地図、現地写真、登場ポケモンとあわせて紹介します。"
        ),
    },
}

# Search Console（2026-09-02〜09-29）で表示1,500回以上・CTR約1%以下、または
# 平均順位9位以下だった県。県別の文面を書く代わりに、設置市町村とポケモンを
# データから入れたタイトル・説明と、市町村別の案内を出す。京都・大阪は
# 9月22日に個別設定へ変えて測定中なので含めない。
# 表示機能の対象であり、個別変更後の県も含む。この集合をそのまま比較群にしない。
MUNICIPALITY_SEO_PREFECTURES = frozenset({
    "青森県", "秋田県", "栃木県", "神奈川県", "新潟県", "富山県", "岐阜県",
    "兵庫県", "山口県", "徳島県", "愛媛県", "福岡県", "鹿児島県",
})

# 表示方法の対象。施策の変更日・比較群の除外履歴は分析ノートで管理する。
# MUNICIPALITY_SEO_PREFECTURES は表示機能を兼ねるため、測定対象とは分ける。
VISIT_SEARCH_INTRO_PREFECTURES = frozenset({"京都府", "埼玉県", "神奈川県"})

# ポケふたが無い県から近いポケふたを測る起点（県庁所在地の県庁）。
# 距離は直線で、移動距離ではない。
EMPTY_PREFECTURE_ORIGINS: dict[str, tuple[str, float, float]] = {
    "山梨県": ("山梨県庁", 35.6639, 138.5684),
    "広島県": ("広島県庁", 34.3966, 132.4596),
    "熊本県": ("熊本県庁", 32.7898, 130.7416),
    "大分県": ("大分県庁", 33.2382, 131.6126),
}
NEAREST_POKEFUTA_LIMIT = 8


def _studio_url(value: object) -> str:
    """写真館（https://pokefuta.com/）の URL だけを通す。データ由来の URL をそのままリンクにしない。"""
    url = str(value or "").strip()
    try:
        parsed = urlparse(url)
    except ValueError:
        return ""
    return url if parsed.scheme == "https" and parsed.netloc == DESIGN_STUDIO_HOST else ""


def _small_photo_url(value: object) -> str:
    """写真は ?size=small だけを使う（medium/large/未指定は原寸の約2MBへリダイレクトされる）。"""
    url = _studio_url(value)
    if not url:
        return ""
    return url if url.endswith("?size=small") else url.split("?", 1)[0] + "?size=small"


def load_design_tags(
    design_path: Path,
    character_path: Path | None = None,
    gundam_path: Path | None = None,
    groups_path: Path | None = None,
) -> tuple[dict[str, list[str]], dict[str, dict]]:
    """写真館の投稿ID → タグ（slug）と、slug → グループ。写真館と同じ付け方（api/design_manhole_tags.json）。

    設置場所に紐付いた投稿（canonical_ref）は作品のグループ、overrides に手で書いた tags はそのまま。
    付け方の正は generate_character_work_pages.design_manhole_tags なので、そこを呼ぶ。
    """
    try:
        from apps.scraper.generate_character_work_pages import (
            DEFAULT_GUNDAM, _is_active as character_active, design_manhole_tags, gundam_work_records, load_ndjson,
        )
        from apps.scraper.manhole_groups import load_groups
    except ModuleNotFoundError as exc:
        if exc.name != "apps":
            raise
        from generate_character_work_pages import (
            DEFAULT_GUNDAM, _is_active as character_active, design_manhole_tags, gundam_work_records, load_ndjson,
        )
        from manhole_groups import load_groups
    if not design_path.exists():
        return {}, {}
    groups = load_groups(groups_path) if groups_path else load_groups()
    records = (
        load_ndjson(character_path or ROOT / "docs" / "character_manholes.ndjson")
        + gundam_work_records(load_ndjson(gundam_path or DEFAULT_GUNDAM))
    )
    data = design_manhole_tags([r for r in records if character_active(r)], load_ndjson(design_path), groups, "")
    tags_by_post = {post_id: post["tags"] for post_id, post in data["posts"].items()}
    return tags_by_post, {group["slug"]: group for group in data["groups"]}


def _card_tags(slugs: list[str], groups: dict[str, dict]) -> list[dict]:
    """カードに出すタグ。子（カープ）があれば親（野球）は省く。写真館のカードと同じ見せ方。"""
    known = [groups[slug] for slug in slugs if slug in groups]
    parents = {group.get("parent") for group in known if group.get("parent")}
    return [group for group in known if group["slug"] not in parents][:DESIGN_CARD_TAG_LIMIT]


def load_design_posts(
    path: Path, tags_by_post: dict[str, list[str]] | None = None,
) -> dict[str, list[dict]]:
    """県 → 写真館に公開投稿されたデザインマンホール（新しい順）。写真と投稿ページの両方があるものだけ。"""
    tags_by_post = tags_by_post or {}
    by_pref: dict[str, list[dict]] = {}
    if not path.exists():
        return by_pref
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        photo_url = _small_photo_url(row.get("photo_url"))
        source_url = _studio_url(row.get("source_url"))
        prefecture = str(row.get("prefecture") or "")
        if row.get("status") != "active" or not photo_url or not source_url or not prefecture:
            continue
        by_pref.setdefault(prefecture, []).append({
            "id": str(row.get("source_id") or row.get("id") or ""),
            "title": str(row.get("title") or "").strip(),
            "city": str(row.get("city") or "").replace("\u3000", "").strip(),
            "photo_url": photo_url,
            "source_url": source_url,
            "created_at": str(row.get("created_at") or ""),
            "tags": list(tags_by_post.get(str(row.get("source_id") or ""), [])),
        })
    for posts in by_pref.values():
        posts.sort(key=lambda post: post["created_at"], reverse=True)
    return by_pref


def _with_campaign(url: str, slug: str) -> str:
    """写真館への URL に流入元（from=data&pref=<県>）を足す。既存のクエリ・フラグメントは残す。"""
    base, hash_mark, fragment = url.partition("#")
    joiner = "&" if "?" in base else "?"
    return f"{base}{joiner}{campaign_params(slug)}{hash_mark}{fragment}"


def _tag_link(group: dict, slug: str, css: str, count: int | None = None, position: int | None = None) -> str:
    """写真館のタグ別一覧へのチップ。"""
    href = _with_campaign(DESIGN_STUDIO_TAG_URL + quote(group["slug"]), slug)
    count_html = f'<small>{count}</small>' if count is not None else ""
    position_attr = f' data-position="{position}"' if position is not None else ""
    return (
        f'<a class="{css}" href="{escape_attr(href)}" data-track="prefecture_design_manhole_click"{position_attr} '
        f'data-destination="design_manhole_tag" data-content-id="{escape_attr(group["slug"])}" '
        f'data-surface="design_manholes">{escape(group["label"])}{count_html}</a>'
    )


def _design_manhole_section(
    prefecture: str, slug: str, posts: list[dict] | None, groups: dict[str, dict] | None = None,
) -> str:
    """この県で見つかったデザインマンホール。写真館の投稿へのリンク（図鑑に個別ページは作らない）。"""
    if not posts:
        return ""
    groups = groups or {}
    # 県内の投稿についたタグを多い順に。子のタグ（カープ）は親（野球）にも数える
    tag_counts: Counter = Counter()
    for post in posts:
        tag_counts.update(tag for tag in post.get("tags", []) if tag in groups)
    order = list(groups)
    tag_row = ""
    if tag_counts:
        ranked = sorted(tag_counts, key=lambda tag: (-tag_counts[tag], order.index(tag)))
        chips = "".join(
            _tag_link(groups[tag], slug, "design-tag-chip", tag_counts[tag], position)
            for position, tag in enumerate(ranked, start=1)
        )
        tag_row = f'<nav class="design-tag-row" aria-label="{escape_attr(prefecture)}のデザインマンホールをタグで見る">{chips}</nav>'
    cards = []
    for position, post in enumerate(posts[:DESIGN_SHOWCASE_LIMIT], start=1):
        name = post["title"] or "デザインマンホール"
        place = post["city"] or prefecture
        shown_tags = _card_tags(post.get("tags", []), groups)
        card_tags = (
            '<span class="design-card-tags">'
            + "".join(_tag_link(group, slug, "design-card-tag") for group in shown_tags)
            + "</span>"
        ) if shown_tags else ""
        cards.append(
            f'<article class="photo-card">'
            f'<a class="photo-card-image" href="{escape_attr(_with_campaign(post["source_url"], slug))}" '
            f'data-track="prefecture_design_manhole_click" data-position="{position}" '
            f'data-destination="design_manhole" data-content-id="{escape_attr(post["id"])}" '
            f'data-surface="design_manholes">'
            f'<img src="{escape_attr(post["photo_url"])}" '
            f'alt="{escape_attr(place)}で見つかったデザインマンホール「{escape_attr(name)}」の投稿写真" '
            f'loading="lazy" decoding="async" width="640" height="480">'
            f'<span><strong>{escape(name)}</strong><small>{escape(place)}</small></span></a>'
            f'{card_tags}</article>'
        )
    more = (
        f'{len(posts)}枚のうち新しい{DESIGN_SHOWCASE_LIMIT}枚を表示しています。'
        if len(posts) > DESIGN_SHOWCASE_LIMIT else ""
    )
    return f"""
    <section id="design-manholes" aria-labelledby="design-heading">
      <div class="section-heading-row">
        <h2 id="design-heading">{escape(prefecture)}で見つかったデザインマンホール</h2>
        <p>ポケふた以外のご当地デザインマンホールも、写真館にみんなが投稿しています。{more}</p>
      </div>
      {tag_row}
      <div class="photo-showcase-grid">{"".join(cards)}</div>
      <p><a class="inline-link" href="{escape_attr(_with_campaign(DESIGN_STUDIO_LIST_URL, slug))}" data-track="prefecture_design_manhole_click"
        data-destination="design_manholes_list" data-surface="design_manholes">みんなのデザインマンホールを写真館で見る</a></p>
    </section>
"""


def load_visit_guides(path: Path) -> dict[str, dict]:
    """Load curated travel advice; fail the build on malformed editorial data."""
    return json.loads(path.read_text(encoding="utf-8"))


def load_trivia(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {
        entry["prefecture"]: entry
        for entry in entries
        if isinstance(entry, dict) and entry.get("prefecture")
    }


def load_oshi(path: Path) -> dict[str, dict]:
    """県名 → 公式の推しポケモン（pokemon・role・source_url）。
    手で書くデータなので、壊れていたらビルドを止めて気づけるようにする。"""
    if not path.exists():
        return {}
    entries = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, dict] = {}
    for entry in entries:
        prefecture = entry["prefecture"]
        if prefecture not in PREFECTURE_SLUGS:
            raise ValueError(f"unknown prefecture in {path.name}: {prefecture}")
        if not entry.get("pokemon") or not str(entry.get("source_url", "")).startswith("https://"):
            raise ValueError(f"{path.name}: {prefecture} needs pokemon and an https source_url")
        out[prefecture] = entry
    return out


def load_events(path: Path) -> dict[str, list[dict]]:
    if not path.exists():
        return {}
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    events: dict[str, list[dict]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        prefecture = entry.get("prefecture")
        url = str(entry.get("url", "")).strip()
        if not prefecture or not entry.get("title") or not url.startswith("https://"):
            continue
        try:
            entry = {
                **entry,
                "start": date.fromisoformat(entry["start_date"]),
                "end": date.fromisoformat(entry["end_date"]),
            }
        except (KeyError, TypeError, ValueError):
            continue
        events.setdefault(prefecture, []).append(entry)
    return events


def _format_date(value: date) -> str:
    return f"{value.year}年{value.month}月{value.day}日"


def _active_events(events: list[dict] | None, today: date) -> list[dict]:
    return [e for e in events or [] if e["end"] >= today]


def _headline_event(events: list[dict] | None, today: date | None = None) -> dict | None:
    """検索結果に出したい県の新着（新しいポケふたの発表など）。

    prefecture_events.json の項目に headline があれば、start_date から headline_until
    （無ければ end_date）まで、タイトル・説明文・ヒーローの導入の先頭に使う。
    告知の期間（end_date）が短くても、検索結果には少し長めに出せるよう期限を分けている。
    """
    today = today or datetime.now(JST).date()
    for event in events or []:
        headline = str(event.get("headline", "")).strip()
        if not headline:
            continue
        try:
            until = date.fromisoformat(event["headline_until"]) if event.get("headline_until") else event["end"]
        except (TypeError, ValueError):
            until = event["end"]
        if event["start"] <= today <= until:
            return event
    return None


def _event_status(event: dict, today: date) -> str:
    return "開催中" if event["start"] <= today else "まもなく開催"


def _events_html(events: list[dict] | None, today: date | None = None) -> str:
    today = today or datetime.now(JST).date()
    active = _active_events(events, today)
    if not active:
        return ""
    items = []
    for event in active:
        status = _event_status(event, today)
        description = str(event.get("description", "")).strip()
        items.append(
            '<div class="event-item">'
            f'<span class="event-status">{escape(status)}</span>'
            f'<strong><a href="{escape_attr(event["url"])}" target="_blank" '
            'rel="noopener noreferrer" data-track="prefecture_event_click" '
            f'data-destination="event">{escape(event["title"])}</a></strong>'
            + (f"<p>{escape(description)}</p>" if description else "")
            + '<p class="event-period">期間: '
            f'{_format_date(event["start"])}〜{_format_date(event["end"])}</p>'
            "</div>"
        )
    return (
        '<section class="event-card" aria-labelledby="event-heading">\n'
        '      <h2 id="event-heading">開催中のイベント・スタンプラリー</h2>\n'
        f'      {"".join(items)}\n'
        "    </section>\n\n    "
    )


def _parks_html(prefecture: str, parks: list[dict] | None, total: int = 0) -> str:
    """この県のポケモン公園（dataset/pokemon_park.tsv、pokemon_parks.load_parks）。推しポケモンの遊具がある公園で、
    どの公園にも開園記念のポケふたが1枚ある。公園ごとに園内の蓋・場所の地図・公式のお知らせへ。
    total は全国の公園の数（特集へのリンクに添える）。"""
    if not parks:
        return ""
    parks = sorted(parks, key=lambda p: (p.get("open_date", ""), p.get("id", "")))
    oshi = list(dict.fromkeys(p["pokemon"] for p in parks if p.get("pokemon")))
    items = []
    for park in parks:
        mid = park["manhole_id"]
        host = pokemon_parks.host_place(park)
        opened = pokemon_parks.open_date_label(park)
        meta = "・".join(x for x in (park.get("city", ""), host, f"{opened}開園" if opened else "") if x)
        links = [
            f'<a href="/manholes/{quote(mid)}/" data-track="prefecture_park_click" '
            f'data-destination="manhole" data-content-id="{escape_attr(mid)}">園内のポケふた</a>'
        ]
        if park.get("lat") and park.get("lng"):
            maps = f"https://www.google.com/maps/search/?api=1&query={park['lat']},{park['lng']}"
            links.append(
                f'<a href="{escape_attr(maps)}" target="_blank" rel="noopener noreferrer" '
                f'data-track="prefecture_park_click" data-destination="google_maps" '
                f'data-content-id="{escape_attr(mid)}">場所の地図</a>'
            )
        url = park.get("official_url", "")
        if pokemon_parks.is_official_url(url):
            links.append(
                f'<a href="{escape_attr(url)}" target="_blank" rel="noopener noreferrer" '
                f'data-track="prefecture_park_click" data-destination="official" '
                f'data-content-id="{escape_attr(mid)}">公式のお知らせ</a>'
            )
        tile = tile_image_url(mid, ROOT / "dataset" / "manhole" / "image")
        thumb = (
            f'<a class="park-thumb" href="/manholes/{quote(mid)}/" data-track="prefecture_park_click" '
            f'data-destination="manhole_photo" data-content-id="{escape_attr(mid)}">'
            f'<img {responsive_attrs(tile, "72px")} alt="{escape_attr(park["name"])}のポケふた" '
            'loading="lazy" decoding="async" width="72" height="72"></a>'
            if tile else '<span class="park-thumb" aria-hidden="true"></span>'
        )
        items.append(
            f'<div class="park-item">{thumb}<div>'
            f'<strong>{escape(park["name"])}</strong>'
            + (f'<p class="event-period">{escape(meta)}</p>' if meta else "")
            + f'<p class="park-links">{" ・ ".join(links)}</p></div></div>'
        )
    lead = (
        f"{'・'.join(oshi)}など、ポケモンの遊具がある公園が{len(parks)}か所あります。"
        "どの公園にも開園記念のポケふたが1枚あり、ポケふたを見たあとに子どもと遊べます。"
    )
    count = f"（{total}か所）" if total else ""
    return (
        '<section class="event-card park-card" aria-labelledby="park-heading">\n'
        f'      <h2 id="park-heading">{escape(prefecture)}のポケモン公園</h2>\n'
        f'      <p>{escape(lead)}</p><div class="park-list">{"".join(items)}</div>\n'
        f'      <p class="park-feature"><a href="{pokemon_parks.FEATURE_PATH}" data-track="prefecture_park_click" '
        f'data-destination="feature">全国のポケモン公園とポケふた{count}</a></p>\n'
        "    </section>\n\n    "
    )


def _wanted_html(prefecture: str, slug: str, wanted: dict | None) -> str:
    """設置が発表されたが写真がまだ届いていない（緯度経度が分からない）ポケふたへの投稿の呼びかけ。

    投稿の写真の GPS から図鑑に仮番号で載せる（provisional_manholes.py）。場所の一覧は
    dataset/provisional_wanted.json から、図鑑に同じ自治体の蓋が入ったものを除いたもの。
    """
    places = (wanted or {}).get("places") or []
    if not places:
        return ""
    items = []
    for place in places:
        pokemons = "・".join(str(p) for p in place.get("pokemons") or [] if p)
        items.append(
            f'<li><strong>{escape(str(place["city"]))}</strong> {escape(str(place.get("place") or ""))}'
            + (f'<small>{escape(pokemons)}</small>' if pokemons else "")
            + "</li>"
        )
    source_url = str((wanted or {}).get("source_url") or "")
    feature = str((wanted or {}).get("feature") or "")
    sources = []
    if source_url.startswith("https://"):
        sources.append(
            f'<a href="{escape_attr(source_url)}" target="_blank" rel="noopener noreferrer">設置の発表</a>'
        )
    if feature:
        sources.append(f'<a href="/features/{quote(feature)}/">新作特集</a>')
    return (
        '<section class="wanted-card" id="wanted" aria-labelledby="wanted-heading">\n'
        '      <span class="event-status">緯度経度を調べています</span>\n'
        f'      <h2 id="wanted-heading">{escape(prefecture)}の新しいポケふた、写真の投稿をお願いします</h2>\n'
        f'      <p>設置が発表された次の{len(places)}か所は、まだ写真が届いていないため、図鑑に正確な場所を載せられていません。'
        "現地で撮った写真をデザインマンホール投稿から送ってもらえると、写真の位置から図鑑に載せます。</p>\n"
        f'      <ul class="wanted-list">{"".join(items)}</ul>\n'
        f'      <a class="wanted-cta" href="{escape_attr(upload_url("", slug, provisional=True))}" target="_blank" '
        'rel="noopener noreferrer" data-track="prefecture_wanted_upload_click" '
        'data-destination="pokefuta_design_manhole_new">写真を投稿する</a>\n'
        + (f'      <p class="wanted-source">{" ・ ".join(sources)}</p>\n' if sources else "")
        + "    </section>\n\n    "
    )


def build_rankings(records: list[dict]) -> dict[str, int | None]:
    counts = Counter(record.get("prefecture", "") for record in records)
    installed_counts = [
        counts[pref] for pref in PREFECTURE_ORDER if counts[pref] > 0
    ]
    return {
        pref: (
            1 + sum(other > counts[pref] for other in installed_counts)
            if counts[pref]
            else None
        )
        for pref in PREFECTURE_ORDER
    }


def _trivia_html(
    prefecture: str, trivia_entry: dict | None, count: int, pending: list[str] | None = None
) -> str:
    entries = (trivia_entry or {}).get("trivia", [])
    selected = entries[0] if entries else None
    if selected:
        source_url = str(selected.get("source_url", "")).strip()
        source = ""
        if source_url.startswith("https://"):
            source = (
                f'<a href="{escape_attr(source_url)}" target="_blank" '
                f'rel="noopener noreferrer">'
                f'{escape(selected.get("source_label", "出典"))}</a>'
            )
        return (
            f'<p>{escape(selected["text"])}</p>'
            f'<div class="trivia-source">{source}</div>'
        )
    if count:
        municipalities = (trivia_entry or {}).get("municipality_count", 0)
        if not municipalities:
            # トリビアは公式の枚数から作るので、仮番号の蓋しか無い県（群馬）は持たない。発表された枚数で書く
            if pending:
                return (
                    f"<p>{escape(prefecture)}で設置が発表されたポケふたは{count + len(pending)}枚。"
                    f"図鑑に載っているのは{count}枚で、{escape('・'.join(pending))}の{len(pending)}か所は"
                    "写真が届くのを待っています。</p>"
                )
            return f"<p>{escape(prefecture)}には{count}枚のポケふたがあります。</p>"
        return (
            f"<p>{escape(prefecture)}では{count}枚のポケふたを"
            f"{municipalities}自治体で巡れます。</p>"
        )
    return (
        f"<p>{escape(prefecture)}では、現在ポケふたの設置を確認できていません。"
        "今後の新しい設置情報をお待ちください。</p>"
    )


def _record_date(record: dict) -> datetime | None:
    for key in ("first_seen", "added_at", "last_updated"):
        value = str(record.get(key, "")).strip()
        if not value:
            continue
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            continue
        # 呼び出し側は JST 基準の cutoff など
        # tz-aware な値と比較するので、タイムゾーン無しの文字列が紛れ込んでも
        # 比較で例外にならないよう UTC を補う。
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def _affiliate_card_html(prefecture: str, slug: str, records: list[dict]) -> str:
    """PC だけの楽天トラベル（宿・レンタカー）の写真つきカード。スマホには出さない。
    2026-12-08 に外した文字の枠（#972）は AdSense のすぐ上で、AdSense のクリック率も下げた。
    今度は AdSense から離し、トリビアとマンホール一覧のあいだに置く。設置済みのふたが無い県には出さない。"""
    installed = [r for r in records if r.get("installed") is not False]
    if not installed:
        return ""
    image_url, image_alt = "", ""
    for record in sorted(installed, key=lambda item: (item.get("city", ""), str(item.get("id", "")))):
        url = tile_image_url(str(record.get("id", "")).strip(), ROOT / "dataset" / "manhole" / "image")
        if url:
            image_url, image_alt = url, f"{manhole_name(record)}のポケふた"
            break
    return rakuten.card_html(
        f"{prefecture}のポケふためぐりに",
        f"{prefecture}のポケふたは{len(installed)}枚。泊まりで回る宿や、ふたの間を移動するレンタカーを楽天トラベルで探せます。",
        event="prefecture_affiliate_click", surface="prefecture_card",
        prefecture=prefecture, pref_slug=slug, image_url=image_url, image_alt=image_alt,
    )


_LAZY = 'loading="lazy" '


def _hero_photos(records: list[dict]) -> str:
    """ヒーローに出す蓋の写真（一覧タイルと同じ切り抜き）。最初の画面で、この県の蓋が見えるように。
    自治体が偏らないよう、まず自治体ごとに1枚ずつ、足りなければ残りから一覧と同じ順で埋める。"""
    tiles = []
    for record in sorted(
        (r for r in records if r.get("installed") is not False),
        key=lambda item: (item.get("city", ""), str(item.get("id", ""))),
    ):
        mid = str(record.get("id", "")).strip()
        url = tile_image_url(mid, ROOT / "dataset" / "manhole" / "image")
        if url:
            tiles.append((str(record.get("city", "")), mid, manhole_name(record), url))
    seen_cities: set[str] = set()
    first_per_city = []
    for tile in tiles:
        if tile[0] not in seen_cities:
            seen_cities.add(tile[0])
            first_per_city.append(tile)
    picked = (first_per_city + [t for t in tiles if t not in first_per_city])[:HERO_PHOTO_LIMIT]
    if not picked:
        return ""
    links = "".join(
        f'<a href="/manholes/{quote(mid)}/" data-track="prefecture_manhole_click" '
        f'data-position="{position}" data-destination="{escape_attr(mid)}" '
        f'data-content-id="{escape_attr(mid)}" data-surface="hero_photos">'
        f'<img {responsive_attrs(url, "(min-width: 960px) 140px, 70px")} alt="{escape_attr(name)}のポケふた" '
        # 3枚目からは PC で隠す（PAGE_CSS）。遅延読み込みにして、隠れている PC では取りにいかない
        f'{_LAZY if position > 2 else ""}decoding="async" width="360" height="360"></a>'
        for position, (_, mid, name, url) in enumerate(picked, start=1)
    )
    return f'<div class="hero-photos" data-count="{len(picked)}">{links}</div>'


def _pokemon_card(name: str, count: int, pokemon_slugs: dict[str, str]) -> str:
    slug = pokemon_slugs.get(name) or pokemon_slugs.get(normalize_katakana(name))
    content = (
        f"<strong>{escape(name)}</strong>"
        f"<span>{count}枚のポケふたに登場</span>"
    )
    if slug:
        return (
            f'<a class="pokemon-card" href="/pokemon/{quote(slug)}/" '
            f'data-track="prefecture_pokemon_click" '
            f'data-destination="{escape_attr(slug)}">{content}</a>'
        )
    return f'<article class="pokemon-card">{content}</article>'


def _pokemon_cards(records: list[dict], pokemon_slugs: dict[str, str]) -> str:
    counts = Counter(
        pokemon
        for record in records
        for pokemon in set(clean_pokemons(record))
    )
    if not counts:
        return '<p class="empty-state">現在、掲載できるポケモンはいません。</p>'
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    featured = "".join(
        _pokemon_card(name, count, pokemon_slugs)
        for name, count in ranked[:12]
    )
    remaining = ranked[12:]
    if not remaining:
        return featured
    more = "".join(
        _pokemon_card(name, count, pokemon_slugs)
        for name, count in remaining
    )
    return (
        f'{featured}<details class="pokemon-more">'
        f'<summary>ほか{len(remaining)}種類のポケモンを見る</summary>'
        f'<div class="pokemon-more-grid">{more}</div>'
        f'</details>'
    )


def _visits_url(slug: str) -> str:
    return f"https://pokefuta.com/visits?{campaign_params(slug)}"


def _nearby_url(slug: str) -> str:
    return f"https://pokefuta.com/nearby?{campaign_params(slug)}"


def _photo_asset_url(record: dict, photo: dict) -> str:
    manhole_id = str(record.get("id", "")).strip()
    local_image = ROOT / "dataset" / "manhole" / "image" / f"{manhole_id}_latest.jpeg"
    if manhole_id and local_image.exists():
        return f"/manhole/image/{quote(manhole_id)}_latest.jpeg"
    # The snapshot's original URL is an unsigned R2 S3 endpoint, not a public
    # delivery URL. A missing local download must degrade to "no photo".
    return ""


def _photo_entries(
    records: list[dict], photos: dict[str, dict]
) -> list[tuple[dict, dict]]:
    entries = []
    for record in records:
        photo = photos.get(str(record.get("id", "")))
        if photo and _photo_asset_url(record, photo):
            entries.append((record, photo))
    return sorted(
        entries,
        key=lambda item: str(item[1].get("created_at", "")),
        reverse=True,
    )


def _cover_photo_url(entries: list[tuple[dict, dict]]) -> str:
    """検索結果のサムネイルと共有カードに使う、県を代表する現地写真の絶対URL。
    写真の点数が高いものを選び、同点は ID 順にして日ごとに入れ替わらないようにする。"""
    if not entries:
        return ""
    record, photo = min(
        entries,
        key=lambda item: (-float(item[1].get("quality_score") or 0), str(item[0].get("id", ""))),
    )
    return f"{BASE_URL}{_photo_asset_url(record, photo)}"


def _date_modified(records: list[dict], entries: list[tuple[dict, dict]]) -> str:
    """ページの中身が最後に変わった日（JST）。蓋が加わった日と、写真が投稿された日のうち新しい方。
    last_updated は取り込みのたびに一括で進むので使わない。"""
    stamps = [str(record.get("added_at") or "") for record in records]
    stamps += [str(photo.get("created_at") or "") for _, photo in entries]
    latest = None
    for stamp in stamps:
        try:
            moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        except ValueError:
            continue
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=JST)
        latest = moment if latest is None or moment > latest else latest
    return latest.astimezone(JST).date().isoformat() if latest else ""


def _split_photographed(
    records: list[dict], photos: dict[str, dict]
) -> tuple[list[tuple[dict, dict]], list[dict]]:
    """(photo_entries, unphotographed_records) — the same "id は撮影済み
    集合に無い" 差分判定を、詳細ページの写真セクションと /prefectures/
    一覧のギャラリーの両方で使う。"""
    entries = _photo_entries(records, photos)
    photo_ids = {str(record.get("id", "")) for record, _ in entries}
    unphotographed = [
        record for record in records
        if str(record.get("id", "")) not in photo_ids
    ]
    return entries, unphotographed


def _photo_section(
    prefecture: str,
    slug: str,
    records: list[dict],
    photos: dict[str, dict],
) -> str:
    installed_records = [
        record for record in records if record.get("installed") is not False
    ]
    total = len(installed_records)
    entries, unphotographed_records = _split_photographed(installed_records, photos)
    with_photo = len(entries)
    missing = max(total - with_photo, 0)
    coverage = round(with_photo / total * 100) if total else 0

    if total == 0:
        return (
            '<div class="photo-empty-state">'
            f'<strong>{escape(prefecture)}の設置情報を追跡中です</strong>'
            '<p>設置を確認でき次第、地図・詳細・写真投稿先をこのページへ追加します。</p>'
            '<a class="inline-link" href="/summary/" '
            'data-track="prefecture_summary_click" data-destination="summary">'
            '全国のポケふたを見る</a></div>'
        )

    if coverage >= 65:
        lead = "現地写真から、次に訪れたいポケふたを選べます。"
    elif with_photo:
        lead = "現地写真が集まり始めています。旅の記録を次の人の目印にしてください。"
    else:
        lead = "設置場所は地図と一覧で確認できます。現地で撮った最初の1枚を募集中です。"

    gallery_cards = []
    for position, (record, photo) in enumerate(entries[:PHOTO_SHOWCASE_LIMIT], start=1):
        mid = str(record.get("id", "")).strip()
        name = manhole_name(record)
        pokemons = "・".join(clean_pokemons(record)) or "ポケモン"
        poster = str(photo.get("display_name", "") or "").strip()
        profile_url = poster_profile_url(photo.get("public_user_id"))
        if profile_url:
            profile_url = f"{profile_url}?{campaign_params(slug)}"
        poster_html = ""
        if poster:
            if profile_url:
                poster_html = (
                    f'<small class="photo-card-poster"><a href="{escape_attr(profile_url)}" '
                    f'target="_blank" rel="noopener noreferrer" '
                    f'aria-label="{escape_attr(poster)}さんの公開スタンプ帳を開く">'
                    f'{escape(poster)}さんの投稿</a></small>'
                )
            else:
                poster_html = f'<small class="photo-card-poster">{escape(poster)}さんの投稿</small>'
        gallery_cards.append(
            f'<article class="photo-card">'
            f'<a class="photo-card-image" href="/manholes/{quote(mid)}/" '
            f'data-track="prefecture_photo_click" data-position="{position}" '
            f'data-destination="{escape_attr(mid)}" data-surface="photo_gallery">'
            f'<img src="{escape_attr(_photo_asset_url(record, photo))}" '
            f'alt="{escape_attr(name)}のポケふた投稿写真" '
            f'loading="lazy" decoding="async" width="640" height="480">'
            f'<span><strong>{escape(name)}</strong><small>{escape(pokemons)}</small>'
            f'</span></a>{poster_html}'
            f'<a class="photo-card-upload" href="{escape_attr(upload_url(mid, slug, provisional=bool(record.get("provisional"))))}" '
            f'data-track="prefecture_photo_upload_start" data-position="{position}" '
            f'data-destination="upload" data-content-id="{escape_attr(mid)}" '
            f'data-surface="photo_gallery" '
            f'data-photo-state="has_photo">このポケふたに写真を追加</a>'
            f'</article>'
        )
    gallery_html = (
        f'<div class="photo-showcase-grid">{"".join(gallery_cards)}</div>'
        if gallery_cards else ""
    )

    missing_records = unphotographed_records[:3]
    contribution_cards = []
    for position, record in enumerate(missing_records, start=1):
        mid = str(record.get("id", "")).strip()
        name = manhole_name(record)
        pokemons = "・".join(clean_pokemons(record)) or "ポケモン"
        contribution_cards.append(
            f'<a class="contribution-card" href="{escape_attr(upload_url(mid, slug, provisional=bool(record.get("provisional"))))}" '
            f'data-track="prefecture_photo_upload_start" data-position="{position}" '
            f'data-destination="upload" data-content-id="{escape_attr(mid)}" '
            f'data-surface="photo_contribution" '
            f'data-photo-state="missing">'
            f'<span>写真募集中</span><strong>{escape(name)}</strong>'
            f'<small>{escape(pokemons)}</small><b>最初の写真を投稿 →</b></a>'
        )
    contribution_html = (
        '<div class="contribution-panel">'
        f'<div><strong>写真未掲載のポケふたは{missing}地点</strong>'
        '<p>対象を選んだ後にログインします。投稿写真は詳細ページとこの県ページに掲載されます。</p></div>'
        f'<div class="contribution-grid">{"".join(contribution_cards)}</div></div>'
        if missing_records
        # 全点に写真が付いた県で出していた「すべてのポケふたに現地写真が
        # あります」の帯は出さない。すぐ上の掲載率バーが 100% を出していて
        # 情報が重複するうえ、帯の CTA はヒーローの「投稿するポケふたを選ぶ」
        # と同じ #manhole-list 行きで、導線としても増えていなかった。
        else ""
    )
    return (
        '<div class="photo-inventory">'
        f'<div><strong>{with_photo}<span> / {total}地点</span></strong>'
        f'<p>{escape(lead)}</p></div>'
        '<div class="coverage-meter" role="meter" aria-label="現地写真の掲載率" '
        f'aria-valuemin="0" aria-valuemax="100" aria-valuenow="{coverage}">'
        f'<span style="width:{coverage}%"></span></div><b>{coverage}%</b></div>'
        f'{gallery_html}{contribution_html}'
    )


def _manhole_sort_key(item: dict) -> tuple[str, str]:
    return item.get("city", ""), str(item.get("id", ""))


def _manhole_cards(
    records: list[dict], photos: dict[str, dict] | None = None, slug: str = "", keep_order: bool = False
) -> str:
    """keep_order: 渡した順に並べる（/trip/ の「回るポケふた」は回る順）。既定は市区町村・ID順。"""
    photos = photos or {}
    if not records:
        return '<p class="empty-state">現在、この都道府県のポケふたは未設置です。</p>'
    cards = []
    for position, record in enumerate(
        records if keep_order
        else sorted(records, key=_manhole_sort_key),
        start=1,
    ):
        mid = str(record.get("id", "")).strip()
        display_name = manhole_name(record)
        pokemons = "・".join(clean_pokemons(record)) or "ポケモン"
        # 小さいタイルは蓋でいっぱいの画像（{id}_lid.jpeg）。無ければ代表写真の正方形
        tile_url = tile_image_url(mid, ROOT / "dataset" / "manhole" / "image")
        image_html = (
            f'<img {responsive_attrs(tile_url, "(min-width: 960px) 260px, 40vw")} '
            f'alt="{escape_attr(display_name)}のポケふた" loading="lazy" decoding="async" '
            f'width="720" height="720">'
            if tile_url
            # 写真館（マイ旅・探す）の写真無しタイルと同じストライプ。
            else '<span class="manhole-placeholder" aria-hidden="true"></span>'
        )
        preinstall_badge_html = (
            '<span class="manhole-preinstall-badge">🚧 設置前</span>'
            if record.get("installed") is False
            else ""
        )
        is_preinstall = record.get("installed") is False
        has_photo = (
            not is_preinstall
            and mid in photos
            and bool(_photo_asset_url(record, photos[mid]))
        )
        photo_label = (
            "設置後に投稿可能"
            if is_preinstall
            else ("投稿写真あり" if has_photo else "写真募集中")
        )
        photo_class = (
            " photo-pending"
            if is_preinstall
            else (" photo-ready" if has_photo else " photo-needed")
        )
        upload_label = "写真を追加" if has_photo else "写真を投稿"
        maps_url = google_maps_url(record)
        # 蓋の写真そのものが詳細への導線になったので、カード内に「詳細」
        # ボタンは置かない（写真館が /nearby のタイルから「経路を見る」を外し、
        # タイル全体を詳細リンクにしたのと同じ整理）。
        maps_html = (
            f'<a href="{escape_attr(maps_url)}" target="_blank" rel="noopener noreferrer" '
            f'data-geo-label="{escape_attr(geo_label(record))}" '
            f'data-track="prefecture_google_maps_click" data-position="{position}" '
            f'data-destination="google_maps" data-content-id="{escape_attr(mid)}" '
            f'data-surface="manhole_actions">経路案内</a>'
            if maps_url else ""
        )
        upload_html = (
            f'<a class="upload" href="{escape_attr(upload_url(mid, slug, provisional=bool(record.get("provisional"))))}" '
            f'data-track="prefecture_photo_upload_start" data-position="{position}" '
            f'data-destination="upload" data-content-id="{escape_attr(mid)}" '
            f'data-surface="manhole_actions" '
            f'data-photo-state="{"has_photo" if has_photo else "missing"}">{upload_label}</a>'
            if not is_preinstall else ""
        )
        actions_class = "manhole-actions preinstall-actions" if is_preinstall else "manhole-actions"
        actions_html = (
            f'<div class="{actions_class}">{maps_html}{upload_html}</div>'
            if maps_html or upload_html else ""
        )
        cards.append(
            f'<article class="manhole-card" data-manhole-id="{escape_attr(mid)}" '
            f'id="manhole-{escape_attr(mid)}">'
            f'<a class="manhole-detail" href="/manholes/{quote(mid)}/" '
            f'data-track="prefecture_manhole_click" data-position="{position}" '
            f'data-destination="{escape_attr(mid)}" data-content-id="{escape_attr(mid)}" '
            f'data-surface="manhole_card">'
            f'{image_html}<span class="manhole-shade" aria-hidden="true"></span>'
            f'<span class="manhole-badges">{preinstall_badge_html}'
            f'<b class="photo-status{photo_class}">{photo_label}</b></span>'
            f'<span class="manhole-copy"><strong>{escape(display_name)}</strong>'
            f'<small>{escape(pokemons)}</small></span></a>'
            f'{actions_html}</article>'
        )
    return "".join(cards)


def _related_prefectures(
    prefecture: str, empty_prefectures: set[str] | None = None
) -> str:
    """同じ地方の都道府県への導線。

    `empty_prefectures` を渡すと、ポケふたが1枚も無い県をリンクから外す。
    大分→熊本のように、行き止まりから行き止まりへ送るのを防ぐため
    （どちらも0枚で、実測の engagementRate は 0.28 と 0.30）。
    渡さないときは従来どおり地方の全県を並べる。
    """
    empty_prefectures = empty_prefectures or set()
    region_name = ""
    region_prefs: list[str] = []
    for name, prefectures in REGIONS:
        if prefecture in prefectures:
            region_name = name
            region_prefs = prefectures
            break
    links = "".join(
        f'<a href="/prefectures/{PREFECTURE_SLUGS[name]}/" '
        f'data-track="prefecture_related_click" '
        f'data-destination="{PREFECTURE_SLUGS[name]}">{escape(name)}</a>'
        for name in region_prefs
        if name != prefecture and name not in empty_prefectures
    )
    if not links:
        return ""
    return (
        f'<p class="related-label">{escape(region_name)}のポケふた</p>'
        f'<div class="related-links">{links}</div>'
    )


# 自治体名を書いているトリビア（「最多は北九州の5枚で、次いで太宰府の3枚です」など）
_MUNICIPALITY_TRIVIA_TYPES = {"municipality_concentration", "single_municipality"}


def _trivia_municipality_links(records: list[dict], paths: dict[str, str]) -> dict[str, str]:
    """トリビア文中の自治体名（city の「北九州」）→ 市区町村ページのパス。ページがある自治体だけ。

    トリビアは city（接尾辞なし）で書かれ、市区町村ページは municipality_label（「北九州市」）で
    引くので、県内のレコードから対応を作る。
    """
    links: dict[str, str] = {}
    for record in records:
        city = str(record.get("city") or "").strip()
        path = paths.get(municipality_label(record))
        if city and path:
            links.setdefault(city, path)
    return links


def _link_municipalities(text: str, links: dict[str, str]) -> str:
    """エスケープ済みの文に、自治体名ごとに最初の1回だけ市区町村ページへのリンクを張る。"""
    if not links:
        return escape(text)
    # 長い名前を先に試す（「東大阪」の中の「大阪」を拾わない）
    pattern = re.compile("|".join(re.escape(escape(c)) for c in sorted(links, key=len, reverse=True)))
    linked: set[str] = set()

    def _sub(match: re.Match) -> str:
        label = match.group(0)
        city = next(c for c in links if escape(c) == label)
        if city in linked:
            return label
        linked.add(city)
        # data-track が無いと外側の県カード（prefectures_index_click）として記録されるので、
        # 県ページの市区町村リンクと同じイベント名で、出どころを surface で分ける
        path = escape_attr(links[city])
        return (
            f'<a href="{path}" data-track="prefecture_municipality_click" '
            f'data-surface="prefectures_index_trivia" data-destination="{path}">{label}</a>'
        )

    return pattern.sub(_sub, escape(text))


def _index_card_trivia_html(
    trivia_entry: dict | None,
    municipality_links: dict[str, str] | None = None,
) -> str:
    """都道府県トリビア（/summary/ の _build_prefecture_info_section と同じ
    データ源・同じ内容、同じ pokemon_coverage 選定ロジックを
    select_full_coverage_pokemon() として共有）。トリビアが無い都道府県は
    静かに何も足さない — summary 側の記録件数ベースの代替文言まで複製すると
    2箇所の言い回しがズレていく元になるので、ここでは「データがある分だけ
    載せる」に留める。

    ポケモンバッジ（pokemon_html）は trivia の有無と無関係に判定する。
    summary 側の _build_prefecture_info_section も同様に、facts が無くても
    バッジだけは出す作りなので、ここで trivia_list が空だからと一緒に
    握りつぶすと2ページの内容がズレる。
    """
    top_coverage = select_full_coverage_pokemon(
        (trivia_entry or {}).get("pokemon_coverage", [])
    )
    top_coverage_label = (top_coverage or {}).get("label")
    pokemon_html = (
        f'<p class="prefecture-card-trivia-pokemon">'
        f'<span class="prefecture-card-trivia-label">都道府県トリビア</span>'
        f'{escape(top_coverage_label)}</p>'
        if top_coverage_label else ""
    )
    trivia_list = (trivia_entry or {}).get("trivia", [])
    facts_html = "".join(
        "<li>"
        + (
            _link_municipalities(entry["text"], municipality_links or {})
            if entry.get("type") in _MUNICIPALITY_TRIVIA_TYPES
            else escape(entry["text"])
        )
        + "</li>"
        for entry in trivia_list[:3]
        if entry.get("text")
    )
    if not pokemon_html and not facts_html:
        return ""
    facts_block = (
        f'<ul class="prefecture-card-trivia-facts">{facts_html}</ul>'
        if facts_html else ""
    )
    return (
        '<div class="prefecture-card-trivia">'
        f"{pokemon_html}"
        f"{facts_block}"
        "</div>"
    )


def _index_card_campaign_html(
    events_list: list[dict] | None, today: date | None = None
) -> str:
    """開催中スタンプラリー等の告知を、詳細ページの _events_html() と同じ
    データ源（dataset/prefecture_events.json）・同じ判定ロジック
    （_active_events()/_event_status()）から1行の告知バッジとして出す。
    詳細（期間・説明文）は引き続き詳細ページ側だけの役割。"""
    today = today or datetime.now(JST).date()
    active = _active_events(events_list, today)
    if not active:
        return ""
    event = active[0]
    status = _event_status(event, today)
    return (
        f'<a class="prefecture-card-campaign" href="{escape_attr(event["url"])}" '
        'target="_blank" rel="noopener noreferrer" '
        'data-track="prefectures_index_campaign_click">'
        f'🎫 {status}: {escape(event["title"])}</a>'
    )


# 1県の行に出すポケふたのポケモンの数。残りは「ほかN匹」にして県のページへ送る
LOCAL_POKEMON_PER_ROW = 6


def _pokemon_link(name: str, pokemon_slugs: dict[str, str]) -> str:
    slug = pokemon_slugs.get(name) or pokemon_slugs.get(normalize_katakana(name))
    if not slug:
        return escape(name)
    return (
        f'<a href="/pokemon/{quote(slug)}/" data-track="prefectures_index_pokemon_click" '
        f'data-destination="{escape_attr(slug)}">{escape(name)}</a>'
    )


def local_pokemon_rows(
    records_by_pref: dict[str, list[dict]], oshi: dict[str, dict]
) -> list[dict]:
    """47都道府県それぞれの「ご当地ポケモン」= 公式の推しポケモン＋その県の
    ポケふたに描かれたポケモン（多い順）。ポケふたの無い県も行を残す
    （「ポケモン 都道府県」で来た人に、無い県も無いと分かるようにする）。"""
    rows = []
    for name in PREFECTURE_ORDER:
        records = records_by_pref.get(name, [])
        counts = Counter(p for r in records for p in set(clean_pokemons(r)))
        ranked = [p for p, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
        rows.append({
            "prefecture": name,
            "slug": PREFECTURE_SLUGS[name],
            # 県カード（count-badge）・県のページと同じく仮番号の蓋も数える。
            # 全国の合計（公式のみ）とは違い、同じ行のポケモン欄と同じレコードを数える
            "count": len(records),
            "planned": bool(records) and all(r.get("installed") is False for r in records),
            "oshi": oshi.get(name),
            "pokemon": ranked,
        })
    return rows


def _atlas_rows(records_by_pref, oshi, pokemon_slugs):
    """Preview-only search data. Photos stay in the existing HTML gallery."""
    rows = local_pokemon_rows(records_by_pref, oshi or {})
    regions = {name: region for region, names in REGIONS for name in names}
    for row in rows:
        name = row["prefecture"]
        row["region"] = regions[name]
        row["lids"] = {
            str(r["id"]): clean_pokemons(r) for r in records_by_pref.get(name, []) if r.get("id")
        }
        names = row["pokemon"] + (row["oshi"] or {}).get("pokemon", [])
        row["links"] = {p: pokemon_slugs.get(p) or pokemon_slugs.get(normalize_katakana(p))
                        for p in names}
    return rows


def _atlas_loader(prefecture=""):
    # Don't fetch the preview assets or dataset on ordinary visits.
    return f"""<script data-region="{escape_attr(prefecture)}">
    (() => {{
      const key = 'pokefuta:atlas:v1';
      const enabled = () => {{
        try {{ return localStorage.getItem(key) === 'on'; }} catch {{ return false; }}
      }};
      const initial = enabled();
      function refresh() {{ if (initial !== enabled()) location.reload(); }}
      window.addEventListener('storage', refresh);
      window.addEventListener('pageshow', refresh);
      if (!initial) return;
      const region = document.currentScript.dataset.region;
      const css = document.createElement('link');
      css.rel = 'stylesheet';
      css.href = '/assets/pref-atlas.css';
      css.onload = () => import('/assets/pref-atlas.js')
        .then(m => m.start(region))
        .catch(error => console.warn('県ページのプレビューを読み込めませんでした', error));
      document.head.append(css);
    }})();
    </script>"""


def _local_pokemon_section(rows: list[dict], pokemon_slugs: dict[str, str]) -> str:
    body = []
    for row in rows:
        oshi = row["oshi"]
        oshi_html = (
            "・".join(_pokemon_link(p, pokemon_slugs) for p in oshi["pokemon"])
            + f'<span class="local-pokemon-role">{escape(oshi["role"])}</span>'
            if oshi else '<span class="local-pokemon-none">—</span>'
        )
        shown = row["pokemon"][:LOCAL_POKEMON_PER_ROW]
        rest = len(row["pokemon"]) - len(shown)
        if shown:
            lids_html = "・".join(_pokemon_link(p, pokemon_slugs) for p in shown)
            if rest > 0:
                lids_html += f' <a class="local-pokemon-more" href="/prefectures/{row["slug"]}/">ほか{rest}匹</a>'
        else:
            lids_html = '<span class="local-pokemon-none">ポケふたは未設置</span>'
        if row["planned"]:
            count_html = "設置予定"
        else:
            count_html = f'{row["count"]}枚' if row["count"] else "0枚"
        body.append(
            "<tr>"
            f'<th scope="row"><a href="/prefectures/{row["slug"]}/" '
            f'data-track="prefectures_index_table_click" data-destination="{row["slug"]}">'
            f'{escape(row["prefecture"])}</a></th>'
            f"<td>{oshi_html}</td>"
            f"<td>{lids_html}</td>"
            f'<td class="local-pokemon-count">{count_html}</td>'
            "</tr>"
        )
    oshi_count = sum(1 for row in rows if row["oshi"])
    return f"""<section class="local-pokemon" aria-labelledby="local-pokemon-heading">
      <h2 id="local-pokemon-heading">47都道府県のご当地ポケモン一覧</h2>
      <p class="local-pokemon-lead">公式の「推しポケモン」（ポケモンローカルActs）がいるのは{oshi_count}道県です。
        ここでは推しポケモンと、各都道府県のポケふた（ポケモンマンホール）に描かれたポケモンを、
        その土地のご当地ポケモンとしてまとめました。ポケモン名からポケモンごとのポケふた一覧へ、県名から設置場所の地図へ移れます。</p>
      <div class="local-pokemon-scroll">
        <table class="local-pokemon-table">
          <thead><tr><th scope="col">都道府県</th><th scope="col">推しポケモン（公式）</th>
            <th scope="col">ポケふたのポケモン</th><th scope="col">枚数</th></tr></thead>
          <tbody>{"".join(body)}</tbody>
        </table>
      </div>
      <p class="local-pokemon-source">推しポケモンの出典:
        <a href="https://local.pokemon.jp/municipality/" target="_blank" rel="noopener noreferrer">ポケモンローカルActs（公式）</a>。
        ポケふたのポケモンは公式のマンホール情報から日次で集計しています。</p>
    </section>"""


def _experiment_page(html: str, surface: str, data: dict, links: str = "") -> str:
    """A の静的 HTML をそのまま残し、対象面だけに比較用の表示と計測を足す。"""
    assets = Path(__file__).resolve().parents[1] / "web" / "assets"
    script = (assets / "prefecture-experiment.js").read_text(encoding="utf-8")
    script = script.replace("__DETAIL_END__", DETAIL_EXPERIMENT_END.isoformat())
    css = (assets / "prefectures.css").read_text(encoding="utf-8")
    head = (
        '<style>.pref-pending main.page { visibility: hidden; }</style>'
        f'<style id="pref-photo-style" media="not all">{css}</style>\n'
        f'<script data-surface="{surface}">{script}</script>\n'
    )
    html = html.replace("</head>", head + "</head>", 1)
    # 計測は共通ローダーの init 後。地図や広告の DOM は作り直さない。
    if links:
        html = html.replace("</main>", f'<template id="pref-photo-links">{links}</template></main>', 1)
    html = html.replace("</main>", f'</main><script>window.PrefTest?.render({json_for_script(data)})</script>', 1)
    return html.replace(
        'window.PokefutaAnalytics.bindClickTracking(',
        'window.PrefTest?.measure(window.PokefutaAnalytics);\n    window.PokefutaAnalytics.bindClickTracking(', 1,
    )


def build_index_page(
    records_by_pref: dict[str, list[dict]],
    photos: dict[str, dict] | None = None,
    trivia: dict[str, dict] | None = None,
    events: dict[str, list[dict]] | None = None,
    pokemon_slugs: dict[str, str] | None = None,
    oshi: dict[str, dict] | None = None,
    *, experiment: bool = False,
) -> str:
    """Generate /prefectures/index.html — the real destination for every
    "都道府県から探す" link site-wide (top page quicklink/stat tile, shared
    header nav, SP tab bar). Those all used to point at the top page's
    #sec-pref anchor because this page didn't exist yet.

    Cards started as a close mirror of map.html's own prefecture picker
    panel (code badge, NEW badge, count badge), and real-device feedback
    then asked for more than that panel shows: every real photo (not
    capped at 8 like map.html's row), a visible city/municipality name per
    photo, an explicit "detail page" link (the whole card was already a
    link, but that wasn't obvious enough on a phone), and any active
    campaign/event for the prefecture. The gallery is now a small photo
    grid with captions rather than map.html's circular icon row, since a
    caption doesn't read well on a 54px circle. The card's main action
    still differs from map.html's version on purpose: there it filters
    the in-app map; here, on a static page with no map state to filter,
    the whole card (plus the explicit link at the bottom) links straight
    to the prefecture's detail page.

    Also carries the same 都道府県トリビア content /summary/'s prefecture
    cards show (dataset/prefecture_trivia.json via load_trivia()) — same
    source, same text, deliberately not re-derived or reworded — and the
    same active-campaign data prefecture detail pages show
    (dataset/prefecture_events.json via load_events()), as a compact
    one-line badge instead of the detail page's full description+dates.
    """
    photos = photos or {}
    trivia = trivia or {}
    # トリビアの自治体名から市区町村ページへリンクする（ページがある自治体だけ）
    municipality_paths: dict[str, dict[str, str]] = {}
    for (prefecture, muni_name), path in municipality_page_paths(
        [r for items in records_by_pref.values() for r in items]
    ).items():
        municipality_paths.setdefault(prefecture, {})[muni_name] = path
    events = events or {}
    # 全国の枚数は公式の枚数（仮番号の蓋は県のカードには出すが、全国の合計には入れない）
    total = sum(1 for records in records_by_pref.values() for r in records if not r.get("provisional"))
    # マンホールが1枚も無い都道府県はこのページに出さない（region_section()
    # 側の実際のフィルタと二重管理にならないよう、ここでは案内文の数字だけ
    # 同じ条件で数える）。
    listed_count = sum(1 for records in records_by_pref.values() if records)
    # 県単位のコンプリート状況。残り枚数（全国で十数枚）は動きが遅くて
    # 進捗として読めないが、残っているのは少数の県に固まっているので
    # 「残りN県」なら1県埋まるたびに数字が動く。
    completion = build_completion(
        records_by_pref,
        {str(manhole_id) for manhole_id in photos},
        order=PREFECTURE_ORDER,
    )
    canonical = f"{BASE_URL}/prefectures/"
    # 「47都道府県 ご当地ポケモン 一覧」「都道府県 ポケモン」で月1万回ほど出ているのに
    # トップ（ポケふた一覧）に着地して CTR 1〜2% だった（GSC 2026-11-10〜12-02）。
    # パンくず・サイト内リンクの名前は「都道府県から探す」のまま、検索結果に出る
    # title・説明文・見出しだけ、その検索に答える一覧に寄せる。
    breadcrumb_name = "都道府県から探す"
    title = "47都道府県のご当地ポケモン一覧｜推しポケモンとポケふた"
    oshi = oshi or {}
    local_rows = local_pokemon_rows(records_by_pref, oshi)
    oshi_phrase = f"公式の推しポケモン{len(oshi)}道県と、" if oshi else ""
    description = (
        f"47都道府県のご当地ポケモンを一覧に。{oshi_phrase}"
        f"{listed_count}都道府県・計{total}枚のポケふた（ポケモンマンホール）に描かれたポケモンを県別にまとめました。"
        f"現地写真がそろっているのは{completion.complete_count}都道府県。"
    )
    json_ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "description": description,
        "url": canonical,
        "inLanguage": "ja",
        "isPartOf": {"@type": "WebSite", "name": "ポケふた図鑑", "url": f"{BASE_URL}/"},
        "breadcrumb": {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "ポケふた図鑑", "item": f"{BASE_URL}/"},
                {"@type": "ListItem", "position": 2, "name": breadcrumb_name, "item": canonical},
            ],
        },
    }
    recent_cutoff = datetime.now(JST) - timedelta(days=30)

    covers: dict[str, int] = {}

    def prefecture_card(name: str) -> str:
        records = records_by_pref.get(name, [])
        count = len(records)
        code = f"{PREFECTURE_ORDER.index(name) + 1:02d}"
        slug = PREFECTURE_SLUGS[name]
        # installed:false（設置予定・未設置）は "実際にそこにある1枚" の証拠として
        # 数えない。_manhole_cards / map_points と同じ規約（このファイル内で
        # 繰り返し使われている `installed is not False` フィルタ）に合わせる。
        installed_records = [r for r in records if r.get("installed") is not False]
        recent_count = sum(
            1 for record in installed_records
            if (added := _record_date(record)) and added >= recent_cutoff
        )
        # region_section() が count==0 の都道府県を呼び出し元で除外しているので
        # ここに来る時点で count は常に1以上。
        new_badge_html = (
            '<span class="prefecture-new-badge">'
            '<img src="/assets/icon-fire.svg" alt="" aria-hidden="true">NEW</span>'
            if recent_count else ""
        )
        # 「あと何枚でこの県が終わるか」をカードの時点で見せる。ギャラリーに
        # 「写真募集中」タイルは並ぶが、それを数えないと残りが分からなかった。
        entry = completion.by_prefecture(name)
        if entry is None:
            completion_badge_html = ""
        elif entry.is_complete:
            completion_badge_html = (
                '<span class="prefecture-complete-badge">写真コンプリート</span>'
            )
        else:
            completion_badge_html = (
                f'<span class="prefecture-remaining-badge">あと{entry.missing}枚</span>'
            )
        # 実機フィードバック: 8枚に絞らず実在する写真は全部出す。キャプションは
        # 正本のマンホール名 compose_display_name()（地図の見出しと同じ。
        # 同一自治体で重複するものは place_label で区別済み、曖昧なものはポケモン名付き）。
        # 施設名の無い一意な蓋は title の「宮城県/加美町」になり、都道府県ごとの
        # カードでも県名が付くが、名前はどの画面でも同じにする方針なので削らない。
        def _caption(record: dict) -> str:
            # title も無いレコードだけ、住所から復元した自治体名（「指宿」→「指宿市」）に落とす
            return compose_display_name(record) or municipality_label(record) or name

        photographed, unphotographed_records = _split_photographed(installed_records, photos)
        unphotographed = sorted(
            unphotographed_records,
            key=lambda r: (r.get("city", ""), str(r.get("id", ""))),
        )
        if experiment and photographed:
            # 写真は既存ギャラリーから再利用。推しが同数なら撮影データの新しい方。
            favorites = set(oshi.get(name, {}).get("pokemon", []))
            covers[slug] = max(
                range(len(photographed)),
                key=lambda i: len(favorites.intersection(clean_pokemons(photographed[i][0]))),
            )
        gallery_items = [
            f'<a class="prefecture-card-photo" href="/manholes/{quote(str(record.get("id", "")))}/" '
            f'aria-label="{escape_attr(_caption(record))}のポケふたの詳細を開く">'
            # 小さいタイルは蓋でいっぱいの画像（{id}_lid.jpeg）。無ければ代表写真の正方形
            f'{card_image(tile_image_url(str(record.get("id", "")), ROOT / "dataset" / "manhole" / "image") or _photo_asset_url(record, photo), sizes="80px")}'
            f'<span class="prefecture-card-photo-city" aria-hidden="true">'
            f'{escape(_caption(record))}</span></a>'
            for record, photo in photographed
        ]
        gallery_items += [
            f'<a class="prefecture-card-photo prefecture-card-photo-needed" '
            f'href="/manholes/{quote(str(record.get("id", "")))}/" '
            f'aria-label="{escape_attr(_caption(record))}のポケふた（写真募集中）の詳細を開く">'
            '<span class="prefecture-card-photo-placeholder" aria-hidden="true">写真募集中</span>'
            f'<span class="prefecture-card-photo-city" aria-hidden="true">'
            f'{escape(_caption(record))}</span></a>'
            for record in unphotographed
        ]
        gallery_html = "".join(gallery_items) or '<p class="prefecture-card-photo-empty">まだ投稿写真がありません</p>'
        trivia_html = _index_card_trivia_html(
            trivia.get(name),
            _trivia_municipality_links(records_by_pref.get(name, []), municipality_paths.get(name, {})),
        )
        campaign_html = _index_card_campaign_html(events.get(name))
        detail_link_html = (
            f'<a class="prefecture-card-detail-link" href="/prefectures/{slug}/" '
            f'data-track="prefectures_index_detail_click" data-destination="{slug}">'
            f'{escape(name)}の詳細を見る →</a>'
        )
        opening = card_open("prefecture-card", attrs={
            "data-track": "prefectures_index_click", "data-destination": slug,
        })
        return f"""{opening}
      <a class="prefecture-card-main" href="/prefectures/{slug}/">
        <span class="prefecture-code">{code}</span>
        <span class="prefecture-card-name">{escape(name)}</span>
        <span class="prefecture-card-meta">{completion_badge_html}{new_badge_html}</span>
        <span class="count-badge">{count}枚</span>
      </a>
      {campaign_html}
      {trivia_html}
      <div class="prefecture-card-gallery" aria-label="{escape_attr(name)}のマンホール写真">{gallery_html}</div>
      {detail_link_html}
    </article>"""

    def region_section(region_name: str, prefectures: list[str]) -> str:
        # マンホールが1枚もない都道府県はこの一覧では非表示にする（詳細
        # ページ自体は今後の設置に備えて引き続き生成する）。ここでの
        # 条件は「レコードが1件でもある」で、installed:false（設置予定）
        # だけの都道府県も対象に含む — "installed" という名前は誤解を招く
        # ので listed とする。
        listed = [name for name in prefectures if records_by_pref.get(name)]
        if not listed:
            return ""
        cards = "".join(prefecture_card(name) for name in listed)
        anchor_id = f"region-{PREFECTURE_SLUGS[listed[0]]}"
        return (
            f'<section aria-labelledby="{anchor_id}">'
            f'<h2 id="{anchor_id}" class="region-heading">{escape(region_name)}</h2>'
            f'<div class="prefecture-card-list">{cards}</div>'
            "</section>"
        )

    regions_html = "".join(region_section(name, prefs) for name, prefs in REGIONS)

    # 実機フィードバック: SPだと写真が多い都道府県のカードがかなり長く、
    # 目的の地方まで延々スクロールすることになる。ページ上部に地方への
    # ジャンプリンクを置く（region_section() と同じ「都道府県が1つも
    # 残らない地方は出さない」条件に揃える）。
    region_nav_items = "".join(
        f'<a href="#region-{PREFECTURE_SLUGS[listed[0]]}">{escape(region_name)}</a>'
        for region_name, prefectures in REGIONS
        if (listed := [name for name in prefectures if records_by_pref.get(name)])
    )
    region_nav_html = (
        f'<nav class="region-jump-nav" aria-label="地方から探す">{region_nav_items}</nav>'
        if region_nav_items else ""
    )

    html = f"""<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}｜ポケふた図鑑</title>
  <meta name="description" content="{escape_attr(description)}">
  <meta name="robots" content="index,follow,max-image-preview:large">
  <meta property="og:type" content="website">
  <meta property="og:locale" content="ja_JP">
  {og_site_name("ja_JP")}
  <meta property="og:title" content="{escape_attr(title)}">
  <meta property="og:description" content="{escape_attr(description)}">
  <meta property="og:url" content="{escape_attr(canonical)}">
  <meta property="og:image" content="{OG_IMAGE}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{escape_attr(title)}">
  <meta name="twitter:description" content="{escape_attr(description)}">
  <meta name="twitter:image" content="{OG_IMAGE}">
  <link rel="canonical" href="{escape_attr(canonical)}">
  {hreflang_links("prefectures/")}
  <link rel="icon" href="/assets/pokefuta-marker.svg" type="image/svg+xml">
  <script type="application/ld+json">{json_for_script(json_ld)}</script>
  <style>
    :root {{ color-scheme: light; }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; background: #f7f0df; color: #201b16;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      line-height: 1.65;
    }}
    a {{ color: #176f68; }}
    .page {{ max-width: var(--page-max-wide, 1120px); margin: 0 auto; padding: 20px 16px 56px; }}
    .breadcrumb {{ display: flex; gap: 8px; font-size: .82rem; font-weight: 800; }}
    .breadcrumb a {{ text-decoration: none; }}
    /* 県・市のページと同じヒーローカード。説明だけで終わらせず、地方へのジャンプと
       市区町村ランキング・ポケふた旅への入口をカードの中に置く */
    .index-hero {{
      position: relative; overflow: hidden; margin: 14px 0 24px; padding: 24px 28px;
      border: 1px solid rgba(93,67,35,.15); border-radius: 24px;
      background: linear-gradient(135deg, #fffaf0, #f0e9fb);
      box-shadow: 0 14px 32px rgba(77,56,30,.08);
    }}
    .index-hero::after {{
      content: ""; position: absolute; width: 230px; height: 230px;
      right: -70px; top: -90px; border: 42px solid rgba(126,107,169,.1);
      border-radius: 50%;
    }}
    .index-hero > * {{ position: relative; z-index: 1; }}
    .index-hero .hero-kicker {{ margin: 0; color: #6b4aa2; font-size: .8rem; font-weight: 900; }}
    .index-hero h1 {{ margin: 4px 0 8px; font-size: clamp(1.8rem, 5vw, 2.6rem); line-height: 1.2; }}
    .index-hero p {{ margin: 0; color: #574b41; font-weight: 650; }}
    .region-jump-nav {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px; }}
    .region-jump-nav a {{
      display: inline-flex; align-items: center; min-height: 44px; padding: 0 16px;
      border-radius: 999px; background: #fff; border: 1px solid rgba(93,67,35,.15);
      color: #57408f; font-size: .9rem; font-weight: 850; text-decoration: none;
      white-space: nowrap;
    }}
    .index-hero-links {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }}
    .index-hero-links a {{
      display: inline-flex; align-items: center; min-height: 44px; padding: 0 16px;
      border-radius: 999px; background: #176f68; color: #fff;
      font-size: .88rem; font-weight: 900; text-decoration: none;
    }}
    .index-hero-links a + a {{ background: #6b4aa2; }}
    @media (max-width: 700px) {{
      .index-hero {{ padding: 20px 18px; }}
      .region-jump-nav a {{ padding: 0 13px; font-size: .84rem; }}
    }}
    .region-heading {{
      margin: 28px 0 12px; font-size: 1.05rem; font-weight: 850;
      color: #14544f;
    }}
    /* 以下、map.html の都道府県パネル（pokefuta-map.css の
       .pokefuta-map-page .prefecture-card* / .count-badge*）と
       見た目を揃えるためのカードスタイル。あちらはSPAの絞り込みUIで
       このページには地図の状態が無いため、カード全体を詳細ページへの
       リンクにしている点だけ差分。 */
    .prefecture-card-list {{ display: grid; gap: 10px; }}
    .prefecture-card {{
      min-height: 72px;
    }}
    .prefecture-card-main {{
      display: grid; grid-template-columns: 42px minmax(0,1fr) minmax(96px,auto) auto;
      align-items: center; gap: 10px; width: 100%; min-height: 56px;
      padding: var(--zukan-card-space) var(--zukan-card-space) 8px; text-decoration: none; color: inherit;
    }}
    .prefecture-card-meta {{
      display: inline-flex; align-items: center; justify-content: flex-end;
      min-width: 0; gap: 7px; color: #75685c; font-size: .72rem; font-weight: 850;
      white-space: nowrap;
    }}
    .prefecture-new-badge {{
      display: inline-flex; align-items: center; gap: 3px; min-height: 24px; padding: 0 8px;
      border: 1px solid rgba(243,109,54,.34); border-radius: 999px;
      background: rgba(243,109,54,.1); color: #d65526; font-size: .68rem; font-weight: 950;
    }}
    .prefecture-new-badge img {{ width: 14px; height: 14px; }}
    /* /summary/ の .prefecture-info-* と同じ都道府県トリビア（出典は
       dataset/prefecture_trivia.json、内容は完全に同じ）。クラス名だけ
       このページのカード体系（.prefecture-card-*）に合わせている。 */
    .prefecture-card-trivia {{ padding: 0 12px 10px; }}
    .prefecture-card-trivia-pokemon {{ margin: 0 0 4px; color: #574b41; font-size: .78rem; font-weight: 800; }}
    .prefecture-card-trivia-label {{
      display: inline-flex; width: fit-content; margin-right: 5px; padding: 1px 6px;
      border-radius: 999px; background: #eee7fb; color: #57408f; font-size: .62rem;
      font-weight: 900; vertical-align: 1px;
    }}
    .prefecture-card-trivia-facts {{ margin: 0; padding-left: 1.1rem; color: #716154; font-size: .72rem; line-height: 1.4; }}
    .prefecture-card-trivia-facts a {{ color: #57408f; font-weight: 700; text-decoration: underline; text-underline-offset: 2px; }}
    .prefecture-card-trivia-facts li + li {{ margin-top: .3rem; }}
    /* 実機フィードバックで「写真は全部・市町村名も出したい」と分かった
       ので、地図パネル風の丸アイコン列（.prefecture-card-thumb）から
       キャプション付きの小さな写真グリッドに変更した。 */
    .prefecture-card-gallery {{
      display: grid; grid-template-columns: repeat(auto-fill, minmax(72px, 1fr));
      gap: 8px; padding: 4px 12px 12px;
    }}
    .prefecture-card-photo {{
      display: flex; flex-direction: column; align-items: center; gap: 3px;
      text-decoration: none; color: #574b41; min-width: 0;
    }}
    .prefecture-card-photo img {{
      border: 2px solid rgba(255,255,255,.95); box-shadow: 0 4px 10px rgba(67,38,111,.16);
    }}
    .prefecture-card-photo:hover img, .prefecture-card-photo:focus-visible img {{
      box-shadow: 0 6px 14px rgba(67,38,111,.24), 0 0 0 3px rgba(118,84,170,.18);
      outline: 0;
    }}
    .prefecture-card-photo-city {{
      max-width: 100%; font-size: .66rem; font-weight: 800; text-align: center;
      overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    }}
    .prefecture-card-photo-placeholder {{
      display: flex; align-items: center; justify-content: center; width: 100%;
      aspect-ratio: 1; border-radius: 10px; border: 2px dashed rgba(126,107,169,.3);
      background: rgba(126,107,169,.06); color: #8a7fa8; font-size: .62rem;
      font-weight: 800; text-align: center; padding: 4px;
    }}
    .prefecture-card-photo-empty {{ margin: 0; padding: 0 12px 12px; color: #75685c; font-size: .78rem; }}
    .prefecture-card-campaign {{
      display: block; margin: 0 12px 8px; padding: 6px 10px; border-radius: 10px;
      background: rgba(243,109,54,.1); color: #b8481f; font-size: .74rem; font-weight: 850;
      text-decoration: none;
    }}
    .prefecture-card-detail-link {{
      display: block; margin: 4px 12px 12px; padding: 8px 10px; border-radius: 10px;
      background: rgba(126,107,169,.1); color: #57408f; font-size: .8rem; font-weight: 900;
      text-align: center; text-decoration: none;
    }}
    .prefecture-code {{
      display: inline-grid; min-width: 34px; min-height: 30px; place-items: center;
      border-radius: 8px; background: linear-gradient(135deg, #7e6ba9, #6d55a3); color: #fff;
      box-shadow: inset 0 -2px 0 rgba(0,0,0,.12); font-size: .78rem; font-weight: 900;
    }}
    .prefecture-card-name {{ min-width: 0; color: #191613; font-size: var(--zukan-card-title-size); font-weight: 900; }}
    .prefecture-complete-badge {{
      display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 999px;
      font-size: .68rem; font-weight: 900; background: rgba(58,148,106,.14); color: #2f7a57;
      white-space: nowrap;
    }}
    .prefecture-remaining-badge {{
      display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 999px;
      font-size: .68rem; font-weight: 900; background: rgba(243,109,54,.14); color: #b8481f;
      white-space: nowrap;
    }}
    .count-badge {{
      display: inline-flex; align-items: center; justify-content: center; min-width: 56px;
      min-height: 30px; padding: 0 10px; border-radius: 999px; font-size: .88rem; font-weight: 900;
      background: rgba(126,107,169,.14); color: #654aa0;
    }}
    /* 47都道府県のご当地ポケモン一覧。SP では表を横に送れるようにし、
       県名の列だけ左に固定する */
    .local-pokemon {{
      margin: 0 0 24px; padding: 18px 16px; border-radius: 20px;
      background: #fffaf0; border: 1px solid rgba(93,67,35,.15);
    }}
    .local-pokemon h2 {{ margin: 0 0 6px; font-size: 1.15rem; color: #14544f; }}
    .local-pokemon-lead, .local-pokemon-source {{ margin: 0 0 10px; color: #574b41; font-size: .84rem; }}
    .local-pokemon-source {{ margin: 10px 0 0; font-size: .74rem; color: #75685c; }}
    .local-pokemon-scroll {{ overflow-x: auto; -webkit-overflow-scrolling: touch; }}
    .local-pokemon-table {{ width: 100%; min-width: 560px; border-collapse: collapse; font-size: .84rem; }}
    .local-pokemon-table th, .local-pokemon-table td {{
      padding: 8px 8px; border-bottom: 1px solid rgba(93,67,35,.12); text-align: left; vertical-align: top;
    }}
    .local-pokemon-table thead th {{ color: #75685c; font-size: .74rem; font-weight: 900; white-space: nowrap; }}
    .local-pokemon-table tbody th {{
      position: sticky; left: 0; background: #fffaf0; white-space: nowrap; font-weight: 900;
    }}
    .local-pokemon-table a {{ font-weight: 800; }}
    .local-pokemon-role {{
      display: block; margin-top: 2px; color: #75685c; font-size: .68rem; font-weight: 750;
    }}
    .local-pokemon-none {{ color: #75685c; }}
    .local-pokemon-count {{ white-space: nowrap; font-weight: 850; }}
    .index-hero-links--local {{ margin-top: 14px; }}
    footer {{ margin-top: 24px; color: #75685c; font-size: .8rem; text-align: center; }}
    {CARD_CSS}
  </style>
</head>
<body>
  <main class="page">
    <nav class="breadcrumb" aria-label="パンくず">
      <a href="/">ポケふた図鑑</a><span>›</span>
      <span>都道府県から探す</span>
    </nav>
    <header class="index-hero">
      <p class="hero-kicker">都道府県から探す</p>
      <h1>47都道府県のご当地ポケモンとポケふた</h1>
      <p>各都道府県の推しポケモンとポケふたのポケモンを一覧にしました。ポケふたは{listed_count}都道府県に計{total}枚。地方を選ぶと、その地方の県の写真と設置場所へ移ります。</p>
      <div class="index-hero-links index-hero-links--local">
        <a href="#local-pokemon-heading" data-track="prefectures_index_hero_click" data-destination="local_pokemon">ご当地ポケモン一覧を見る</a>
      </div>
      {region_nav_html}
      <div class="index-hero-links">
        <a href="/municipalities/" data-track="prefectures_index_hero_click" data-destination="municipalities">市区町村ランキング</a>
        <a href="/trip/" data-track="prefectures_index_hero_click" data-destination="trip">1日で回れるポケふた旅</a>
      </div>
    </header>

    {_local_pokemon_section(local_rows, pokemon_slugs or {})}

    <!-- adsense:prefecture -->

    {regions_html}
    <footer><a href="/summary/">全国のポケふた一覧へ戻る</a></footer>
  </main>
  <script src="/assets/analytics.js?v=20261018a"></script>
  <script>
    window.PokefutaAnalytics.init({{
      page_path: '/prefectures/',
      site_type: 'map',
      page_type: 'prefecture_index'
    }});
    window.PokefutaAnalytics.bindClickTracking({{
      event_category: 'prefecture_growth',
      surface: 'prefectures_index'
    }});
  </script>
  {_atlas_loader()}
</body>
</html>
"""
    return _experiment_page(html, "index", covers) if experiment else html


def _prefecture_official_url(records: list[dict]) -> str:
    for record in records:
        candidate = str(record.get("prefecture_site_url", "") or "").strip()
        if not candidate:
            continue
        try:
            parsed = urlparse(candidate)
        except ValueError:
            continue
        if parsed.scheme == "https" and parsed.netloc == "local.pokemon.jp":
            return candidate
    return ""


def _municipality_counts(records: list[dict]) -> list[tuple[str, int]]:
    counts: Counter[str] = Counter()
    for record in records:
        label = municipality_label(record) or str(record.get("city", "")).strip()
        if label:
            counts[label] += 1
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


def _short_prefecture_name(prefecture: str) -> str:
    if prefecture == "北海道":
        return prefecture
    # 接尾辞は1つだけ落とす。続けて落とすと「京都府」→「京都」→「京」になる
    if prefecture[-1:] in ("都", "府", "県"):
        return prefecture[:-1]
    return prefecture


def _seo_config(prefecture: str, records: list[dict]) -> dict[str, str] | None:
    """個別設定、または対象県なら設置データから作るタイトル・説明。"""
    config = PREFECTURE_SEO.get(prefecture)
    if config or prefecture not in MUNICIPALITY_SEO_PREFECTURES:
        return config
    municipalities = [name for name, _ in _municipality_counts(records)]
    if not municipalities:
        return None
    short = _short_prefecture_name(prefecture)
    title_places = "・".join(municipalities[:3]) + ("など" if len(municipalities) > 3 else "")
    pokemons = list(dict.fromkeys(
        name for record in records for name in clean_pokemons(record)
    ))
    pokemon_text = (
        "、" + "・".join(pokemons[:3]) + ("など" if len(pokemons) > 3 else "")
        + "の描かれたデザイン"
        if pokemons else ""
    )
    # str.format に渡すので、データ由来の波括弧はエスケープする。
    def literal(text: str) -> str:
        return text.replace("{", "{{").replace("}", "}}")
    return {
        "search_name": short,
        "title": f"{literal(short)}のポケふた{{count}}枚はどこ？{literal(title_places)}の場所一覧・地図",
        "h1": f"{literal(short)}（{literal(prefecture)}）のポケふた{{count}}枚",
        "description": (
            f"{literal(prefecture)}のポケふた{{count}}枚を一覧と地図で紹介。"
            f"{literal('・'.join(municipalities))}の設置場所と住所"
            f"{literal(pokemon_text)}を確認できます。"
        ),
    }


def _nearest_pokefuta(
    prefecture: str, all_records: list[dict] | None
) -> list[tuple[float, dict]]:
    """ポケふたが無い県の県庁から、直線距離が近い設置済みのポケふた。"""
    origin = EMPTY_PREFECTURE_ORIGINS.get(prefecture)
    if not origin or not all_records:
        return []
    _, lat, lng = origin
    candidates = [
        (distance_km(lat, lng, record["lat"], record["lng"]), record)
        for record in all_records
        if record.get("installed") is not False
        and record.get("prefecture") != prefecture
        and isinstance(record.get("lat"), (int, float))
        and isinstance(record.get("lng"), (int, float))
    ]
    candidates.sort(key=lambda item: (item[0], str(item[1].get("id", ""))))
    return candidates[:NEAREST_POKEFUTA_LIMIT]


def _nearest_prefectures(nearest: list[tuple[float, dict]]) -> list[str]:
    return list(dict.fromkeys(str(record.get("prefecture", "")) for _, record in nearest))


def _visit_search_intro(
    prefecture: str, count: int, records: list[dict], photo_count: int
) -> str:
    """対象県の本文と検索向け説明に同じ訪問価値を伝える。"""
    if prefecture not in VISIT_SEARCH_INTRO_PREFECTURES or not count:
        return ""
    if any(record.get("installed") is False for record in records):
        return ""
    municipalities = [name for name, _ in _municipality_counts(records)]
    if not municipalities:
        return ""
    places = "・".join(municipalities[:3])
    if len(municipalities) > 3:
        places += "など"
    location = f"{places}にあります。"
    if len(municipalities) == 1:
        location = f"すべて{places}にあります。"
    # 写真が一部だけの場合も、全枚に写真があるようには案内しない。
    tools = (
        "現地写真と地図" if photo_count >= count
        else "投稿されている現地写真と地図" if photo_count > 0
        else "一覧と地図"
    )
    if prefecture == "神奈川県":
        pokemons = list(dict.fromkeys(
            name for record in records for name in clean_pokemons(record)
        ))
        designs = (
            "・".join(pokemons[:3]) + ("など" if len(pokemons) > 3 else "")
            + "が描かれたポケふたの"
            if pokemons else ""
        )
        return (
            f"{prefecture}のポケふた{count}枚は、{location}"
            f"{designs}{tools.replace('と地図', '・住所・地図')}をまとめて確認し、"
            "巡る計画を立てられます。"
        )
    return (
        f"{prefecture}のポケふた{count}枚は、{location}"
        f"{tools}で設置場所を確認し、巡る計画を立てられます。"
    )


# 検索結果では公式（ポケモンローカルActs）が1位で、公式の市町村ページも並ぶ。2位のこのページを
# 選んでもらうため、公式に無い「1日で回る所要時間」を title と説明文の先頭に出す。
# 2026-12 に、11/27 から順位と CTR の下げ幅が大きく、所要時間の集計がある3県で試す。
# ほかの県と CTR を比べてから広げるかを決める（Vault: 2026-12-12 PV減少の切り分けと対策案）
DURATION_TITLE_PREFECTURES = frozenset({"愛知県", "千葉県", "栃木県"})


def _duration_seo(
    prefecture: str,
    count: int,
    records: list[dict],
    durations: dict | None,
    trips: list[tuple[str, str, int, str]] | None,
) -> tuple[str, str] | None:
    """(title, 説明文の先頭に足す1文)。時間は本文の「1日で回るには」・ポケふた旅と同じ集計から出す。"""
    if prefecture not in DURATION_TITLE_PREFECTURES or not count or not durations:
        return None
    short = _short_prefecture_name(prefecture)
    # 県の全部を1日で回った記録がある県（千葉・栃木）。集計は設置済みの地点だけなので、
    # 設置予定の蓋があって枚数が合わないときは使わない（「5枚は」と4か所の時間を出さない）
    entry = find_entry(records, durations)
    if entry and not entry.get("measured_label") and len(entry["manhole_ids"]) == count:
        places = "・".join(name for name, _ in _municipality_counts(records)[:2])
        span = duration_range(entry["p25_minutes"], entry["p75_minutes"])
        return (
            f"{short}のポケふた{count}枚｜{places}を1日で回る所要時間・地図",
            f"{places}の{count}枚は、訪れた人の記録では{span}で回れます。",
        )
    # 県の一部のエリアだけ記録がある県（愛知の豊橋）。目安が一部の地点だけのエリアは使わない
    for name, _path, n, time in trips or []:
        if time and "（" not in time:
            return (
                f"{short}のポケふた{count}枚｜{name}{n}枚を回る所要時間・地図",
                f"{name}の{n}枚は、訪れた人の記録では{time}で回れます。",
            )
    return None


def _prefecture_seo(
    prefecture: str,
    count: int,
    records: list[dict] | None = None,
    nearest: list[tuple[float, dict]] | None = None,
    photo_count: int = 0,
) -> tuple[str, str, str]:
    visit_intro = _visit_search_intro(prefecture, count, records or [], photo_count)
    config = _seo_config(prefecture, records or [])
    if config and count:
        values = {key: value.format(count=count) for key, value in config.items()}
        return values["title"], visit_intro or values["description"], values["h1"]

    if not count and nearest:
        short = _short_prefecture_name(prefecture)
        near_prefectures = _nearest_prefectures(nearest)
        near = "・".join(_short_prefecture_name(name) for name in near_prefectures[:3])
        # 8枚が4県以上にまたがるとき（広島→島根・愛媛・香川・高知）、3県だけ挙げて
        # 「その県のポケふた8枚」と読める書き方にしない。
        if len(near_prefectures) > 3:
            near += "など"
        office = EMPTY_PREFECTURE_ORIGINS[prefecture][0]
        return (
            f"{short}のポケふたは？県内は未設置｜近くの{near}の場所一覧",
            (
                f"{prefecture}には現在ポケふたが設置されていません。"
                f"{office}から直線距離が近い順に、{near}のポケふた"
                f"{len(nearest)}枚の場所とポケモンを紹介します。"
            ),
            f"{prefecture}のポケふた",
        )

    # 検索結果では公式の「1市町村1ページ・デザイン画」の結果が並ぶ。全部の蓋に現地写真が
    # そろった県は、県内を写真つきで1ページにまとめていることをタイトルと説明の先頭で示す。
    if count and photo_count >= count:
        return (
            f"{prefecture}のポケふた全{count}枚｜現地写真つき地図・一覧",
            visit_intro or (
                f"{prefecture}のポケふた全{count}枚を、訪れた人が撮った現地写真つきで1つの地図にまとめました。"
                "市町村ごとに探さなくても、県内の設置場所と登場ポケモンをまとめて確認できます。"
            ),
            f"{prefecture}のポケふた",
        )

    title = (
        f"{prefecture}のポケふた{count}枚｜設置場所マップ・ポケモン一覧"
        if count
        else f"{prefecture}のポケふた｜設置状況・ポケモンマンホール情報"
    )
    description = (
        f"{prefecture}にあるポケふた{count}枚の設置場所、登場ポケモン、"
        f"マンホール一覧、全国順位を紹介します。"
        "旅行やポケふた巡りの計画にご活用ください。"
        if count
        else (
            f"{prefecture}のポケふた設置状況を紹介します。"
            "現在の設置枚数や全国のポケモンマンホール情報を確認できます。"
        )
    )
    return title, visit_intro or description, f"{prefecture}のポケふた"


def _municipality_link_item(name: str, count: int, path: str | None) -> str:
    label = (
        f'<a href="{escape_attr(path)}" data-track="prefecture_municipality_click" '
        f'data-surface="municipality_guide" data-destination="{escape_attr(path)}">'
        f'<strong>{escape(name)}</strong></a>'
        if path else f'<strong>{escape(name)}</strong>'
    )
    return f'<li>{label}<span>{count}枚</span></li>'


def _list_breakdown(records: list[dict]) -> str:
    """写真版の市区町村索引。各自治体の先頭カードへ移動する。"""
    installed = [r for r in records if r.get("installed") is not False]
    counts: Counter[str] = Counter()
    anchors = {}
    for record in sorted(installed, key=_manhole_sort_key):
        name = coverage_name(record)
        if not name:
            continue
        counts[name] += 1
        anchors.setdefault(name, "#manhole-" + quote(str(record.get("id", "")).strip(), safe=""))
    municipalities = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    if not municipalities:
        return ""
    items = "".join(
        _municipality_link_item(name, count, anchors[name])
        for name, count in municipalities
    )
    return (
        '<details id="pref-cities" class="list-breakdown"' + (' open' if len(municipalities) <= 8 else '') + '>'
        f'<summary>市区町村から探す（{len(municipalities)}）</summary>'
        f'<ul class="municipality-names">{items}</ul></details>'
    )


def _next_stops(records: list[dict]) -> dict:
    """実測時間・旅程のない県で、設置済みの地点から直線距離が短い順に候補を出す。"""
    stops = [
        r for r in records if r.get("installed") is not False
        and isinstance(r.get("lat"), (int, float)) and isinstance(r.get("lng"), (int, float))
    ]
    if len(stops) < 2:
        return {}
    result = {}
    for start in stops:
        nearby = sorted(
            (distance_km(start["lat"], start["lng"], end["lat"], end["lng"]), str(end["id"]))
            for end in stops if end["id"] != start["id"]
        )
        result[str(start["id"])] = [[mid, round(km * 1000)] for km, mid in nearby[:3]]
    return result


def _municipality_guide(
    prefecture: str, records: list[dict], municipality_paths: dict[str, str] | None = None,
    coverage_text: str = "",
) -> str:
    """coverage_text: 何市町村にあるか（_coverage_text）。あれば「ポケふたがある市町村（5/25）」の段を別に立てず、
    この欄の説明に1文で入れる（ヒーローにも「設置市町村 5/25」があり、段が2つ続いていた。2026-12-20）。"""
    config = _seo_config(prefecture, records)
    municipalities = _municipality_counts(records)
    if not config or not municipalities:
        return ""

    search_name = config["search_name"]
    items = "".join(
        _municipality_link_item(name, count, (municipality_paths or {}).get(name))
        for name, count in municipalities
    )
    if len(municipalities) == 1:
        lead = f"{search_name}のポケふたは{municipalities[0][0]}に設置されています。"
    else:
        names = "・".join(name for name, _ in municipalities[:3])
        lead = f"{search_name}のポケふたは{names}など、{len(municipalities)}自治体にあります。"
    return (
        '<section class="municipality-guide" aria-labelledby="municipality-heading">'
        f'<h2 id="municipality-heading">{escape(search_name)}のポケふたはどこ？市町村別の設置枚数</h2>'
        f'<p>{escape(lead)}{escape(coverage_text)}各地点の住所と行き方は、下の地図と一覧から確認できます。</p>'
        # 「場所一覧を見る」「地図を見る」のジャンプは置かない。地図はこの欄のすぐ下で、
        # ヒーローにも「地図で探す」があり、ボタンの段が場所を取るだけだった
        f'<ul>{items}</ul></section>'
    )


def _municipality_pages_html(
    prefecture: str, records: list[dict], municipality_paths: dict[str, str] | None
) -> str:
    """市区町村ページがある自治体への入口。ページは県の一部を占める自治体にだけある（municipalities.py）。"""
    if not municipality_paths:
        return ""
    items = "".join(
        _municipality_link_item(name, count, municipality_paths[name])
        for name, count in _municipality_counts(records)
        if name in municipality_paths
    )
    if not items:
        return ""
    return (
        '<section class="municipality-guide" aria-labelledby="municipality-pages-heading">'
        f'<h2 id="municipality-pages-heading">{escape(prefecture)}の市区町村から探す</h2>'
        '<p>ポケふたが集まっている市区町村は、地図・一覧・巡る順番を1ページにまとめています。</p>'
        f'<ul>{items}</ul></section>'
    )


def _nearest_pokefuta_html(prefecture: str, nearest: list[tuple[float, dict]]) -> str:
    if not nearest:
        return ""
    office = EMPTY_PREFECTURE_ORIGINS[prefecture][0]
    short = _short_prefecture_name(prefecture)
    first_distance, first = nearest[0]
    stops = "".join(
        f'<li><a href="/manholes/{quote(str(record.get("id", "")))}/" '
        'data-track="prefecture_manhole_click" data-surface="nearest_pokefuta" '
        f'data-position="{position}" '
        f'data-destination="{escape_attr(record.get("id", ""))}" '
        f'data-content-id="{escape_attr(record.get("id", ""))}">'
        f'{escape(guide_stop_name(record))}</a>'
        f'<span>{escape(str(record.get("address") or ""))}・直線約{distance:.0f}km</span>'
        f'<span>{escape("・".join(clean_pokemons(record)))}</span></li>'
        for position, (distance, record) in enumerate(nearest, start=1)
    )
    return (
        '<section class="visit-guide" aria-labelledby="nearest-heading">'
        f'<h2 id="nearest-heading">{escape(short)}から近いポケふた{len(nearest)}枚</h2>'
        f'<p>{escape(prefecture)}には現在ポケふたがありません。'
        f'{escape(office)}からいちばん近いのは{escape(str(first.get("prefecture", "")))}の'
        f'{escape(guide_stop_name(first))}で、直線で約{first_distance:.0f}kmです。'
        '距離は直線のため、移動距離や所要時間は地図アプリで確認してください。</p>'
        f'<ul class="visit-guide-stops">{stops}</ul>'
        '</section>'
    )


def _hero_intro(
    prefecture: str,
    count: int,
    trivia_entry: dict | None,
    coverage: PrefectureCoverage | None = None,
    complete: list[str] | None = None,
    records: list[dict] | None = None,
    photo_count: int = 0,
    pending: list[str] | None = None,
) -> str:
    if not count:
        return (
            f"{prefecture}では、現在ポケふたの設置を確認できていません。"
            "新しい設置情報が入り次第、このページへ追加します。"
        )

    municipality_count = (trivia_entry or {}).get("municipality_count", 0)
    intro = _visit_search_intro(prefecture, count, records or [], photo_count)
    single_municipality_intro = bool(intro) and len(_municipality_counts(records or [])) == 1
    intro = intro or f"{prefecture}には{count}枚のポケふたがあります。"
    # 公式が発表済みでまだ設置前の蓋（installed: false）は count に入っている。「5枚あります」と言い切ると
    # 地図の「設置予定」の札と矛盾する（2026-11 の群馬）ので、何枚がどこで設置待ちかを添える
    planned = [record for record in records or [] if record.get("installed") is False]
    if planned:
        places = "・".join(name for name, _ in _municipality_counts(planned))
        intro += f"うち{len(planned)}枚（{places}）は設置予定で、設置されしだい写真を募集します。"
    # 設置が発表されたのに写真がまだ届いていない蓋がある（provisional_wanted.json）ときは、図鑑に載っている分だけで
    # 「◯◯だけです」と言い切らない
    if not single_municipality_intro and coverage and coverage.covered and not (pending and coverage.covered == 1):
        intro += _coverage_sentence(coverage, complete or [])
    elif not single_municipality_intro and municipality_count:
        intro += f"県内{municipality_count}自治体に広がっています。"
    trivia = (trivia_entry or {}).get("trivia", [])
    if single_municipality_intro:
        trivia = [item for item in trivia if item.get("type") != "single_municipality"]
    if trivia and trivia[0].get("text"):
        fact = str(trivia[0]["text"]).rstrip("。")
        intro += f"{fact}。"
    if pending:
        intro += f"ほかに{'・'.join(pending)}の{len(pending)}か所で設置が発表されていて、写真を待っています。"
    return intro


def _area_word(prefecture: str) -> str:
    """「県内」「都内」「府内」「道内」。"""
    return "道内" if prefecture == "北海道" else prefecture[-1] + "内"


def _coverage_sentence(coverage: PrefectureCoverage, complete: list[str]) -> str:
    """ヒーローの導入に入れる1文。県単位でしか言えない「何市町村にあるか」。"""
    area = _area_word(coverage.prefecture)
    if coverage.is_complete:
        return (
            f"{area}{coverage.total}市町村すべてにあり、"
            f"全市町村にポケふたがある全国{len(complete)}県のひとつです。"
        )
    if coverage.covered == 1:
        only = next(iter(coverage.counts))
        return f"{area}{coverage.total}市町村のうち、ポケふたがあるのは{only}だけです。"
    return f"{area}{coverage.total}市町村のうち{coverage.covered}市町村にあります。"


def _coverage_text(prefecture: str, coverage: PrefectureCoverage | None, pending: list[str] | None) -> str:
    """「市町村別の設置枚数」の説明に足す1文。全市町村にある県・1市町村だけの県は _coverage_html の段のまま（空を返す）。"""
    if not coverage or coverage.covered <= 1 or coverage.is_complete:
        return ""
    text = (
        f"{_area_word(prefecture)}{coverage.total}市町村のうち{coverage.covered}市町村（{coverage.percent}%）にあり、"
        f"ポケふたがある市町村の数は全国{coverage.covered_rank}位です。"
    )
    if pending:
        text += f"ほかに{'・'.join(pending)}の{len(pending)}か所で設置が発表されていて、写真が届きしだい図鑑に載せます。"
    return text


def _coverage_html(
    prefecture: str,
    count: int,
    coverage: PrefectureCoverage | None,
    complete: list[str],
    municipality_paths: dict[str, str] | None = None,
    pending: list[str] | None = None,
) -> str:
    """何市町村にポケふたがあるか。市区町村ページや自治体の公式サイトには無い、県単位の情報。

    pending は設置が発表されたのに写真がまだ届いていない市町村（provisional_wanted.json）。
    あるときは「すべて◯◯に」「◯◯だけ」と言い切らない。
    """
    if not coverage or not coverage.covered or not count:
        return ""
    short = _short_prefecture_name(prefecture)
    paths = municipality_paths or {}

    def municipality_link(name: str, n: int) -> str:
        path = paths.get(name)
        label = f"{escape(name)}（{n}枚）"
        if not path:
            return label
        return (
            f'<a href="{escape_attr(path)}" data-track="prefecture_municipality_click" '
            f'data-surface="municipality_coverage" data-destination="{escape_attr(path)}">{label}</a>'
        )

    multi = coverage.multi
    multi_text = "・".join(municipality_link(name, n) for name, n in multi)
    if coverage.is_complete:
        heading = f"{short}は全{coverage.total}市町村にポケふたがある"
        others = [
            f'<a href="/prefectures/{quote(PREFECTURE_SLUGS[pref])}/" '
            'data-track="prefecture_related_click" data-surface="municipality_coverage" '
            f'data-destination="{escape_attr(PREFECTURE_SLUGS[pref])}">{escape(pref)}</a>'
            if pref != prefecture else f"<b>{escape(pref)}</b>"
            for pref in complete
        ]
        body = (
            f"<p>{escape(prefecture)}の{coverage.total}市町村すべてに、1枚以上のポケふたがあります。"
            + (
                f"2枚以上あるのは{multi_text}で、合わせて{count}枚です。"
                if multi else f"1市町村に1枚ずつ、合わせて{count}枚です。"
            )
            + "</p>"
            f"<p>全市町村にポケふたがあるのは、全国で{'・'.join(others)}の{len(complete)}県です。</p>"
        )
    elif coverage.covered == 1 and pending:
        only = next(iter(coverage.counts))
        heading = f"{short}のポケふたがある市町村"
        body = (
            f"<p>図鑑に載っている{escape(prefecture)}のポケふた{count}枚は{escape(only)}にあります。"
            f"ほかに{escape('・'.join(pending))}の{len(pending)}か所で設置が発表されていて、"
            "写真が届きしだい図鑑に載せます。</p>"
        )
    elif coverage.covered == 1:
        only, only_count = next(iter(coverage.counts.items()))
        heading = f"{short}のポケふたはすべて{only}に"
        body = (
            f"<p>{escape(prefecture)}のポケふた{count}枚は、すべて{escape(only)}にあります。"
            f"{_area_word(prefecture)}{coverage.total}市町村のうち、ポケふたがあるのは{escape(only)}だけです。"
            "一覧と地図は、そのままこのページで確認できます。</p>"
        )
    else:
        heading = f"{short}のポケふたがある市町村（{coverage.covered}/{coverage.total}）"
        body = (
            f"<p>{escape(prefecture)}の{coverage.total}市町村のうち{coverage.covered}市町村"
            + (
                # 写真待ちの市町村は「まだ無い」に入るので、図鑑の数だと断って場所を添える
                f"（{coverage.percent}%）のポケふたが図鑑に載っていて、まだ載っていない市町村は{coverage.uncovered}です。"
                if pending else
                f"（{coverage.percent}%）にポケふたがあり、まだ無い市町村は{coverage.uncovered}です。"
            )
            + f"ポケふたがある市町村の数は全国{coverage.covered_rank}位です。"
            + (f"複数あるのは{multi_text}です。" if multi else "どの市町村も1枚ずつです。")
            + (
                f"ほかに{escape('・'.join(pending))}の{len(pending)}か所で設置が発表されていて、"
                "写真が届きしだい図鑑に載せます。"
                if pending else ""
            )
            + "</p>"
        )
    # 1市町村だけの県（指宿だけの鹿児島など）は「1/43（2%）」のメーターが情報にならないので出さない
    meter = (
        f'<div class="coverage-meter" role="meter" aria-label="ポケふたがある市町村の割合" '
        f'aria-valuemin="0" aria-valuemax="100" aria-valuenow="{coverage.percent}">'
        f'<span style="width:{coverage.percent}%"></span></div>'
        f'<p class="coverage-figure"><b>{coverage.covered}</b> / {coverage.total}市町村'
        f'（{coverage.percent}%）</p>'
        if coverage.covered > 1 else ""
    )
    return (
        '<section class="municipality-guide" aria-labelledby="coverage-heading">'
        f'<h2 id="coverage-heading">{escape(heading)}</h2>'
        f'{meter}'
        f'{body}'
        '<p class="coverage-note">市町村数は総務省の公表値（東京都は特別区を含む）。'
        '政令市は区に分けず1市として数えています。</p>'
        '</section>'
    )


def _guide_stop_address(record: dict) -> str:
    # Google は地点名と住所を区切りなしでつなぎ「長崎市長崎県長崎市尾上町5-6」という
    # スニペットを作っていた（2026-10-20）。県ページ内なので県名を省き、
    # 住所は data-nosnippet で検索結果の抜粋に使わせない（ページ内の表示は変えない）。
    address = str(record.get("address") or "").removeprefix(str(record.get("prefecture") or ""))
    return f'<span data-nosnippet>{escape(address)}</span>' if address else ""


def _visit_guide_html(records: list[dict], guide: dict | None) -> str:
    if not guide:
        return ""
    active_by_id = {
        str(record.get("id", "")): record for record in records
        if record.get("status", "active") == "active"
    }
    by_id = {
        mid: record for mid, record in active_by_id.items()
        if record.get("installed") is not False
    }
    route_groups = guide.get("routes") or [{
        "heading": "",
        "intro": "",
        "manhole_ids": guide.get("manhole_ids", []),
    }]
    stop_ids = [mid for route in route_groups for mid in route.get("manhole_ids", [])]
    allowed_ids = active_by_id if guide.get("allow_preinstallation") else by_id
    # Hide stale or incomplete editorial routes. A guide may opt into known
    # pre-installation stops so they appear automatically after installation.
    if (
        not stop_ids
        or len(stop_ids) != len(set(stop_ids))
        or any(mid not in allowed_ids for mid in stop_ids)
        or (guide.get("require_all_installed") and not set(by_id).issubset(stop_ids))
    ):
        return ""

    def stop_list(route_stop_ids: list[str]) -> str:
        stops = "".join(
            f'<li><a href="#manhole-{escape_attr(mid)}" '
            'data-track="prefecture_photo_candidate_click" data-surface="visit_guide" '
            f'data-destination="manhole_list" data-content-id="{escape_attr(mid)}">'
            f'{escape(guide_stop_name(by_id[mid]))}</a>'
            f'{_guide_stop_address(by_id[mid])}</li>'
            for mid in route_stop_ids if mid in by_id
        )
        return f'<ul class="visit-guide-stops">{stops}</ul>'

    if guide.get("routes"):
        stops_html = '<div class="visit-guide-routes">' + "".join(
            '<details class="visit-guide-route">'
            f'<summary>{escape(route["heading"])}'
            f'（{sum(mid in by_id for mid in route["manhole_ids"])}地点）</summary>'
            f'<p>{escape(route["intro"])}</p>'
            f'{stop_list(route["manhole_ids"])}</details>'
            for route in route_groups
        ) + "</div>"
    else:
        stops_html = stop_list(stop_ids)
    advice = "".join(
        f'<div><h3>{escape(section["heading"])}</h3><p>{escape(section["text"])}</p></div>'
        for section in guide["sections"]
    )
    sources = "・".join(
        f'<a href="{escape_attr(source["url"])}" target="_blank" '
        'rel="noopener noreferrer" data-track="prefecture_official_click" '
        'data-surface="visit_guide" data-destination="travel_source">'
        f'{escape(source["label"])}</a>'
        for source in guide["sources"]
        if urlparse(source["url"]).scheme == "https"
        and urlparse(source["url"]).netloc
    )
    return (
        '<section class="visit-guide" aria-labelledby="visit-guide-heading">'
        f'<h2 id="visit-guide-heading">{escape(guide["heading"])}</h2>'
        f'<p>{escape(guide["intro"])}</p>'
        f'{stops_html}'
        '<div class="municipality-actions">'
        '<a class="inline-link" href="#prefecture-map" data-track="prefecture_map_click" '
        'data-surface="visit_guide" data-destination="prefecture_map">設置場所を地図で見る</a>'
        '<a class="inline-link" href="#visit-advice">回り方を見る</a></div>'
        '<details id="visit-advice" class="visit-advice" open>'
        f'<summary>{escape(guide.get("advice_label", "駅・車での回り方"))}</summary>'
        f'{advice}</details>'
        f'<p class="visit-guide-sources">出典：{sources}'
        f'（確認日：<time datetime="{escape_attr(guide["checked_on"])}">'
        f'{escape(guide["checked_on"])}</time>）</p></section>'
    )


def _visit_duration_html(prefecture: str, records: list[dict], durations: dict | None) -> str:
    # 県の全部が1自治体にあり、全部を1日で回った人が十分いる県だけ（東大阪・所沢など）
    body = duration_html(records, durations or {})
    if not body:
        return ""
    return (
        '<section class="visit-guide" aria-labelledby="visit-duration-heading">'
        f'<h2 id="visit-duration-heading">{escape(prefecture)}のポケふたを1日で回るには</h2>'
        f'{body}</section>'
    )


def _trip_links_html(
    prefecture: str, trips: list[tuple[str, str, int, str]] | None, already: str = ""
) -> str:
    """この県にある「ポケふた旅」のエリアへのリンク（能登半島・上野など、県の一部だけのエリアもここから入れる）。

    すぐ上の所要時間の文で同じエリアへのリンクを出しているときは重ねない。
    """
    links = "".join(
        f'<a href="{escape_attr(path)}" data-track="prefecture_trip_click" data-surface="trip_links" '
        f'data-destination="trip">{escape(name)} {count}枚'
        f'{f"<small>{escape(time)}</small>" if time else ""}</a>'
        for name, path, count, time in trips or []
        if f'href="{path}"' not in already
    )
    if not links:
        return ""
    return (
        '<section class="visit-guide" aria-labelledby="trip-links-heading">'
        f'<h2 id="trip-links-heading">{escape(prefecture)}のポケふた旅</h2>'
        '<p>回る順番、かかる時間の目安、Googleマップで開ける順路をまとめたルート案内です。</p>'
        f'<div class="related-links">{links}</div></section>'
    )


# 都道府県ページと市区町村ページ（generate_municipality_pages.py）で共有する見た目。
# build_page の f-string から外に出したので、波括弧は1つで書く。
PAGE_CSS = """    :root { color-scheme: light; }
    * { box-sizing: border-box; }
    body {
      margin: 0; background: #f7f0df; color: #201b16;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      line-height: 1.65;
    }
    a { color: #176f68; }
    .page { max-width: var(--page-max-wide, 1120px); margin: 0 auto; padding: 20px 16px 56px; }
    .breadcrumb { display: flex; gap: 8px; font-size: .82rem; font-weight: 800; }
    .breadcrumb a { text-decoration: none; }
    .hero {
      position: relative; overflow: hidden; margin-top: 14px; padding: 28px;
      display: grid; grid-template-columns: minmax(0, 1fr); gap: 22px;
      align-items: center;
      border: 1px solid rgba(93,67,35,.15); border-radius: 24px;
      background: linear-gradient(135deg, #fffaf0, #f0e9fb);
      box-shadow: 0 14px 32px rgba(77,56,30,.08);
    }
    /* 右側の要約（.hero-summary）があるときだけ2列。無いページ（/trip/・ランキング）で
       空の280px列が残って見出しが途中で折り返していた */
    .hero:has(> .hero-summary) { grid-template-columns: minmax(0, 1fr) 280px; }
    .hero:has(> .hero-side) { grid-template-columns: minmax(0, 1fr) 300px; }
    .hero-side { position: relative; z-index: 1; display: grid; gap: 12px; }
    .hero-photos { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
    .hero-photos[data-count="1"] { grid-template-columns: minmax(0, 1fr); }
    .hero-photos[data-count="3"] > a:first-child { grid-column: 1 / -1; width: 50%; justify-self: center; }
    .hero-photos a {
      display: block; aspect-ratio: 1; overflow: hidden; border-radius: 50%;
      border: 4px solid white; box-shadow: 0 6px 16px rgba(77,56,30,.16); background: #e9e3d6;
    }
    .hero-photos img { display: block; width: 100%; height: 100%; object-fit: cover; }
    .hero::after {
      content: ""; position: absolute; width: 230px; height: 230px;
      right: -70px; top: -90px; border: 42px solid rgba(126,107,169,.1);
      border-radius: 50%;
    }
    .municipality-guide {
      margin-top: 18px; padding: 22px; border: 1px solid rgba(93,67,35,.15);
      border-radius: 18px; background: #fffaf0;
    }
    .municipality-guide h2 { margin: 0 0 6px; font-size: 1.25rem; }
    .municipality-guide p { margin: 0; color: #62564a; }
    .municipality-guide ul {
      display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0 0; padding: 0;
      list-style: none;
    }
    .municipality-guide li {
      display: inline-flex; align-items: center; gap: 7px; padding: 7px 10px;
      border-radius: 999px; background: #f0e9fb;
    }
    .municipality-guide li span { color: #62564a; font-size: .82rem; font-weight: 800; }
    .municipality-actions { display: flex; flex-wrap: wrap; gap: 14px; margin-top: 14px; }
    .visit-guide > p { color: #62564a; }
    .visit-guide > p.visit-duration { color: #2f2925; font-weight: 600; }
    .visit-guide .related-links small { margin-left: 6px; color: #6b4aa2; font-size: .75rem; }
    .visit-guide > p.visit-duration-note { margin: 6px 0 0; color: #75685c; font-size: .78rem; }
    .visit-guide-stops {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr));
      gap: 10px; list-style: none; padding: 0; margin: 14px 0;
    }
    .visit-guide-stops li { min-width: 0; padding: 12px; border-radius: 12px; background: #f0e9fb; }
    .visit-guide-stops a { display: block; min-height: 44px; font-weight: 850; }
    .visit-guide-stops span { display: block; color: #62564a; font-size: .82rem; overflow-wrap: anywhere; }
    .visit-guide-routes { display: grid; gap: 10px; margin: 16px 0; }
    .visit-guide-route { padding: 14px; border: 1px solid rgba(93,67,35,.15); border-radius: 14px; }
    .visit-guide-route summary { cursor: pointer; font-weight: 850; color: #14544f; }
    .visit-guide-route > p { margin: 10px 0 0; color: #62564a; }
    .visit-advice { margin-top: 18px; }
    .visit-advice summary { cursor: pointer; font-weight: 850; color: #14544f; }
    .visit-advice h3 { margin: 14px 0 6px; font-size: 1rem; }
    .visit-advice p { margin: 0; }
    .visit-guide-sources { font-size: .78rem; overflow-wrap: anywhere; }
    .visit-advice, .manhole-card { scroll-margin-top: 100px; }
    .hero-kicker { margin: 0; color: #6b4aa2; font-size: .8rem; font-weight: 900; }
    .prefecture-hero { gap: 14px 22px; align-items: start; }
    /* 県ページのヒーローは詰める。集計は3枚のカードでなく1行、右上の飾りの輪も出さない
       （スマホで高さ600pxあり、地図が1画面目に入っていなかった） */
    .prefecture-hero::after { display: none; }
    /* PC は写真を横に2枚だけ。2×2 だと写真の列が左の文章より背が高く、文章の下が大きく空いていた（2026-12-20）。
       スマホは見出しの下に4枚を横一列のまま */
    @media (min-width: 701px) {
      .prefecture-hero .hero-photos > a:nth-child(n+3) { display: none; }
      .prefecture-hero .hero-photos[data-count="3"] > a:first-child { grid-column: auto; width: auto; justify-self: stretch; }
    }
    .prefecture-hero .stats { display: flex; flex-wrap: wrap; gap: 4px 16px; margin-top: 12px; }
    .prefecture-hero .stats .stat {
      display: flex; align-items: baseline; gap: 6px; padding: 0; background: none;
    }
    .prefecture-hero .stats .stat span,
    .prefecture-hero .stats .stat small { display: inline; }
    .prefecture-hero .stats .stat strong { display: inline; font-size: 1.15rem; }
    .prefecture-hero .hero-actions { margin-top: 14px; }
    .footer-official { margin: 0 0 8px; }
    .hero-heading { position: relative; z-index: 1; grid-column: 1 / -1; }
    /* スマホ（320px）で「市区町村ランキング」のような長い文節（9文字）が1行に入る大きさを下限にする */
    h1 { margin: 4px 0 8px; font-size: clamp(1.65rem, 7vw, 3.5rem); line-height: 1.15; }
    .prefecture-hero h1 { font-size: clamp(1.65rem, 5vw, 3.5rem); }
    .hero-main > p:last-of-type { max-width: 720px; margin: 0; color: #574b41; font-weight: 650; }
    .hero-summary {
      position: relative; z-index: 1; padding: 16px 18px; border-radius: 17px;
      background: rgba(255,255,255,.74); color: #3a3128;
      box-shadow: inset 0 0 0 1px rgba(93,67,35,.11);
    }
    .hero-summary span {
      display: block; margin-bottom: 6px; color: #6b4aa2;
      font-size: .76rem; font-weight: 900;
    }
    .hero-summary p { margin: 0; font-size: .96rem; font-weight: 800; }
    .stats { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-top: 18px; }
    .stat { padding: 14px; border-radius: 15px; background: rgba(255,255,255,.72); }
    .stat span { display: block; color: #75685c; font-size: .76rem; font-weight: 850; }
    .stat strong { display: block; color: #57408f; font-size: 1.55rem; line-height: 1.3; }
    .stat small { display: block; color: #75685c; font-size: .72rem; font-weight: 800; }
    .stats-3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    .coverage-figure { margin: 6px 0 0 !important; font-weight: 850; color: #57408f !important; }
    .coverage-figure b { font-size: 1.4rem; }
    .municipality-guide .coverage-meter { margin-top: 10px; }
    .municipality-guide p + p { margin-top: 8px; }
    .coverage-note { margin-top: 8px !important; font-size: .75rem; color: #75685c; }
    .hero-actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 18px; }
    .button {
      display: inline-flex; align-items: center; min-height: 44px; padding: 0 16px;
      border-radius: 999px; background: #176f68; color: white; font-weight: 900;
      text-decoration: none;
    }
    .button.primary { background: #b5483c; }
    .button.secondary { background: #6b4aa2; }
    .button.tertiary {
      background: white; color: #176f68; box-shadow: inset 0 0 0 1px #9fc7c2;
    }
    .button.official { background: #8a5a20; }
    .hero-note { margin: 10px 0 0; color: #75685c; font-size: .78rem; font-weight: 750; }
    .hero-utility { margin-top: 10px; }
    .hero-utility:empty { display: none; }
    section {
      margin-top: 22px; padding: 20px; border: 1px solid rgba(93,67,35,.14);
      border-radius: 19px; background: #fffaf0;
      box-shadow: 0 8px 20px rgba(77,56,30,.05);
    }
    h2 { margin: 0 0 12px; font-size: 1.35rem; line-height: 1.35; }
    .section-heading-row {
      display: flex; justify-content: space-between; align-items: flex-start; gap: 16px;
      margin-bottom: 12px;
    }
    .section-heading-row h2, .section-heading-row p { margin: 0; }
    .section-heading-row p { max-width: 520px; color: #75685c; font-size: .86rem; }
    .map-toolbar {
      display: flex; flex-wrap: wrap; justify-content: space-between; gap: 10px;
      align-items: center; margin-bottom: 10px;
    }
    .map-legend { display: flex; flex-wrap: wrap; gap: 10px; color: #62564a; font-size: .78rem; font-weight: 800; }
    .map-legend span { display: inline-flex; align-items: center; gap: 5px; }
    .legend-dot { width: 12px; height: 12px; border: 3px solid white; border-radius: 50%; box-shadow: 0 0 0 1px rgba(32,27,22,.2); }
    .legend-dot.has-photo { background: #2d846c; }
    .legend-dot.needs-photo { background: #d78548; }
    .legend-dot.preinstall { background: #8b8f94; }
    .nearby-link, .inline-link {
      display: inline-flex; align-items: center; min-height: 44px; padding: 0 14px;
      border-radius: 999px; background: #e6f2ef; color: #176f68;
      font-size: .84rem; font-weight: 900; text-decoration: none;
    }
    #prefecture-map { height: 430px; border-radius: 14px; background: #e9e3d6; }
    #prefecture-map.map-empty { display: grid; place-items: center; color: #75685c; font-weight: 850; }
    .map-note { margin: 10px 0 0; color: #75685c; font-size: .8rem; }
    .prefecture-marker {
      width: 28px; height: 28px; border: 4px solid white; border-radius: 50% 50% 50% 8px;
      transform: rotate(-45deg); box-shadow: 0 3px 8px rgba(32,27,22,.35);
    }
    .prefecture-marker.has-photo { background: #2d846c; }
    .prefecture-marker.needs-photo { background: #d78548; }
    .prefecture-marker.preinstall { background: #8b8f94; }
    /* 蓋の写真自体に黒い縁があるので、外側は細い白線と影だけにする（緑の二重線は重かった） */
    .prefecture-marker.clip {
      width: 44px; height: 44px; padding: 0; overflow: hidden; border: 2px solid white;
      border-radius: 50%; transform: none; background: #e9e3d6;
      box-shadow: 0 2px 6px rgba(32,27,22,.45);
    }
    .prefecture-marker.clip img { display: block; width: 100%; height: 100%; object-fit: cover; }
    .map-popup { min-width: 210px; }
    .map-popup img {
      display: block; width: 100%; height: 120px; margin: 8px 0; border-radius: 10px;
      object-fit: cover;
    }
    .map-popup-photo-missing {
      margin: 8px 0; padding: 8px; border-radius: 9px; background: #fff0e5;
      color: #8d4a22; font-size: .78rem; font-weight: 850;
    }
    .map-popup-preinstall {
      margin: 8px 0; padding: 8px; border-radius: 9px; background: #f0ede7;
      color: #625b53; font-size: .78rem; font-weight: 850;
    }
    .map-popup-actions { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 5px; margin-top: 9px; }
    .map-popup-actions.preinstall-actions { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .map-popup-actions a {
      display: grid; place-items: center; min-height: 38px; padding: 5px;
      border-radius: 8px; background: #ece7f7; color: #4f3a79;
      font-size: .72rem; text-align: center; text-decoration: none;
    }
    .map-popup-actions a.upload { background: #b5483c; color: white; }
    .photo-inventory {
      display: grid; grid-template-columns: minmax(0, 1fr) 180px auto; gap: 14px;
      align-items: center; margin-bottom: 16px;
    }
    .photo-inventory strong { color: #57408f; font-size: 1.8rem; line-height: 1; }
    .photo-inventory strong span { color: #75685c; font-size: .9rem; }
    .photo-inventory p { margin: 5px 0 0; color: #62564a; }
    .photo-inventory > b { color: #57408f; }
    .coverage-meter { height: 10px; overflow: hidden; border-radius: 999px; background: #e5ddd0; }
    .coverage-meter span { display: block; height: 100%; border-radius: inherit; background: #6b4aa2; }
    .photo-showcase-grid {
      display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px;
      margin-bottom: 14px;
    }
    .photo-card { overflow: hidden; border: 1px solid rgba(93,67,35,.13); border-radius: 14px; background: white; }
    .photo-card-image { display: block; color: inherit; text-decoration: none; }
    .photo-card-image img {
      display: block; width: 100%; aspect-ratio: 4 / 3; height: auto; object-fit: cover;
      background: #e9e3d6;
    }
    .photo-card-image > span { display: grid; padding: 9px 10px; }
    .photo-card-image small { overflow: hidden; color: #75685c; font-size: .72rem; text-overflow: ellipsis; white-space: nowrap; }
    .photo-card-poster { display: block; padding: 0 10px 9px; overflow: hidden; color: #75685c; font-size: .72rem; text-overflow: ellipsis; white-space: nowrap; }
    .photo-card-poster a { color: #176f68; font-weight: 800; text-decoration: underline; text-underline-offset: 2px; }
    .design-tag-row { display: flex; flex-wrap: wrap; gap: 6px; margin: 0 0 12px; }
    .design-tag-chip, .design-card-tag {
      display: inline-flex; align-items: center; gap: 4px; border-radius: 999px;
      background: #f1ecf8; color: #57408f; font-weight: 800; text-decoration: none;
    }
    .design-tag-chip { min-height: 32px; padding: 4px 12px; font-size: .8rem; }
    .design-tag-chip small { color: #75685c; font-size: .72rem; font-weight: 700; }
    .design-card-tags { display: flex; flex-wrap: wrap; gap: 4px; padding: 0 10px 9px; }
    .design-card-tag { padding: 2px 8px; font-size: .7rem; }
    .photo-card-upload {
      display: grid; place-items: center; min-height: 44px; padding: 6px 9px;
      border-top: 1px solid #ece4d7; color: #176f68; font-size: .75rem;
      font-weight: 900; text-align: center; text-decoration: none;
    }
    .contribution-panel {
      display: grid; grid-template-columns: minmax(220px, .8fr) minmax(0, 1.2fr);
      gap: 14px; align-items: center; padding: 14px; border-radius: 14px;
      background: #fff0e5;
    }
    .contribution-panel p { margin: 4px 0 0; color: #75685c; font-size: .82rem; }
    .contribution-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
    .contribution-card {
      display: grid; min-width: 0; padding: 10px; border-radius: 11px; background: white;
      color: inherit; text-decoration: none;
    }
    .contribution-card span { color: #b5483c; font-size: .68rem; font-weight: 950; }
    .contribution-card small { overflow: hidden; color: #75685c; font-size: .72rem; text-overflow: ellipsis; white-space: nowrap; }
    .contribution-card b { margin-top: 6px; color: #176f68; font-size: .75rem; }
    .photo-empty-state { padding: 18px; border-radius: 14px; background: #f3efe7; }
    .photo-empty-state p { margin: 4px 0 12px; color: #75685c; }
    /* 位置取りの薄いセクションなので、カードではなく小さなチップで並べる（文言は残す） */
    .pokemon-grid { display: flex; flex-wrap: wrap; gap: 6px; }
    .pokemon-card {
      display: inline-flex; align-items: baseline; gap: 6px; padding: 5px 10px;
      border: 1px solid rgba(93,67,35,.13); border-radius: 999px; background: white;
      color: inherit; text-decoration: none;
    }
    .pokemon-card strong { color: #3d2b72; font-size: .86rem; }
    .pokemon-card span { color: #75685c; font-size: .7rem; font-weight: 750; }
    .pokemon-more { grid-column: 1 / -1; }
    .pokemon-more summary {
      width: fit-content; margin: 12px auto 0; padding: 8px 14px;
      border-radius: 999px; background: #eee7fb; color: #57408f;
      cursor: pointer; font-size: .82rem; font-weight: 900;
    }
    .pokemon-more-grid { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }
    .manhole-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 10px; }
    .manhole-card {
      overflow: hidden; border: 1px solid #e9dfc7;
      border-radius: 14px; background: #fffdf7;
      box-shadow: 0 1px 2px rgba(72,55,20,.05), 0 3px 8px rgba(72,55,20,.05);
    }
    .manhole-detail {
      position: relative; display: block; color: inherit; text-decoration: none;
    }
    .manhole-card img, .manhole-placeholder {
      display: block; width: 100%; aspect-ratio: 1 / 1; height: auto; object-fit: cover;
      background: #e9e3d6;
    }
    .manhole-placeholder {
      background: repeating-linear-gradient(45deg, #cdbf9f 0 10px, #c2b390 10px 20px);
    }
    .manhole-shade {
      position: absolute; inset: 0;
      background: linear-gradient(to top, rgba(30,22,10,.62) 0%, rgba(30,22,10,0) 46%);
    }
    .manhole-badges {
      position: absolute; top: 8px; right: 8px; display: grid; gap: 4px; justify-items: end;
    }
    .manhole-copy {
      position: absolute; right: 12px; bottom: 10px; left: 12px;
      min-width: 0; color: white; text-shadow: 0 1px 3px rgba(0,0,0,.45);
    }
    .manhole-copy strong, .manhole-copy small { display: block; }
    .manhole-copy small {
      overflow: hidden; font-size: .75rem; opacity: .92;
      text-overflow: ellipsis; white-space: nowrap;
    }
    .photo-status {
      display: inline-flex; width: fit-content; padding: 2px 7px;
      border-radius: 999px; font-size: .68rem; font-weight: 800;
      box-shadow: 0 1px 3px rgba(30,22,10,.25);
    }
    .photo-ready { background: #e4f2ee; color: #176f68; }
    .photo-needed { background: #fff0e5; color: #9b4b20; }
    .photo-pending { background: #f0ede7; color: #6f6254; }
    .manhole-actions {
      display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr);
      border-top: 1px solid #ece4d7;
    }
    .manhole-actions a {
      display: grid; place-items: center; min-height: 44px; padding: 5px;
      color: #57408f; font-size: .76rem; font-weight: 900; text-align: center;
      text-decoration: none;
    }
    .manhole-actions a + a { border-left: 1px solid #ece4d7; }
    /* 写真館のタイルは色面のボタンを持たないので、ここも塗り潰しをやめて
       写真館の淡いタグ色（#fdeae2 / #bf5640）に寄せる。赤ベタのボタンが
       全カードに並ぶと、写真より先にボタンの列が目に入っていた。 */
    .manhole-actions a.upload { background: #fdeae2; color: #bf5640; }
    .journey-loop { background: linear-gradient(135deg, #f1f8f6, #f5effc); }
    .journey-steps {
      display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px;
      margin: 14px 0;
    }
    .journey-step { padding: 12px; border-radius: 12px; background: white; font-size: .82rem; font-weight: 850; }
    .journey-step span { display: block; color: #6b4aa2; font-size: .7rem; }
    .journey-actions { display: flex; flex-wrap: wrap; gap: 8px; }
    .manhole-preinstall-badge {
      display: inline-block; padding: 2px 8px;
      border-radius: 999px; background: #f1ede4; color: #6b5d44;
      font-size: .74rem; font-weight: 700; white-space: nowrap;
      box-shadow: 0 1px 3px rgba(30,22,10,.25);
    }
    .trivia-card {
      border-left: 5px solid #7e6ba9;
      background: linear-gradient(135deg, #fffaf0, #f4effd);
    }
    .trivia-kicker {
      display: inline-flex; margin: 0 0 6px; padding: 3px 9px;
      border-radius: 999px; background: #6b4aa2; color: white;
      font-size: .72rem; font-weight: 900;
    }
    .trivia-card p { margin: 0; font-size: 1.05rem; font-weight: 750; }
    .trivia-source { margin-top: 8px; font-size: .78rem; }
    .event-card {
      border-left: 5px solid #176f68;
      background: linear-gradient(135deg, #fffaf0, #edf8f2);
    }
    .event-item + .event-item { margin-top: 14px; }
    .park-card { border-left-color: #c2410c; background: linear-gradient(135deg, #fffaf0, #fff1e6); }
    .park-card > p { margin: 6px 0 12px; font-size: .92rem; }
    .park-list { display: grid; gap: 14px; }
    @media (min-width: 701px) { .park-list { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px 24px; } }
    .park-item { display: grid; grid-template-columns: 72px minmax(0, 1fr); gap: 12px; align-items: center; }
    .park-item strong { display: block; }
    .park-item p { margin: 4px 0 0; font-size: .88rem; }
    .park-thumb { display: block; width: 72px; aspect-ratio: 1; overflow: hidden; border-radius: 50%;
      border: 3px solid white; box-shadow: 0 4px 10px rgba(77,56,30,.14); background: #e9e3d6; }
    .park-thumb img { display: block; width: 100%; height: 100%; object-fit: cover; }
    .park-links { display: flex; flex-wrap: wrap; gap: 4px 0; }
    .park-links a, .park-feature a { color: #14544f; font-weight: 800; }
    .park-feature { margin: 14px 0 0; font-size: .88rem; }
    .wanted-card {
      border-left: 5px solid #5b4392;
      background: linear-gradient(135deg, #fbf8ff, #f1ecfb);
    }
    .wanted-card .event-status { background: #5b4392; }
    .wanted-card p { margin: 6px 0 0; font-size: .92rem; }
    .wanted-list { margin: 10px 0 0; padding-left: 1.2em; }
    .wanted-list li { margin: 4px 0; }
    .wanted-list small { margin-left: 6px; color: #6b5d8f; }
    .wanted-cta {
      display: inline-flex; margin-top: 12px; padding: 10px 18px; border-radius: 999px;
      background: #5b4392; color: white; font-weight: 900; text-decoration: none;
    }
    .wanted-source { font-size: .8rem !important; color: #6b6b6b; }
    .event-status {
      display: inline-flex; margin: 0 0 6px; padding: 3px 9px;
      border-radius: 999px; background: #176f68; color: white;
      font-size: .72rem; font-weight: 900;
    }
    .event-item strong { display: block; }
    .event-item strong a { color: #14544f; }
    .event-item p { margin: 6px 0 0; font-size: .92rem; }
    .event-period { color: #75685c; font-size: .78rem; }
    .empty-state { margin: 0; color: #75685c; }
    .related-label { margin: 0 0 6px; color: #75685c; font-size: .75rem; font-weight: 850; }
    .related-links { display: flex; flex-wrap: wrap; gap: 6px; }
    .related-links a {
      padding: 3px 9px; border-radius: 999px; background: #f3efe7;
      color: #6b5a8c; font-size: .76rem; font-weight: 800; text-decoration: none;
    }
    #related-heading { font-size: .95rem; color: #75685c; }
    footer { margin-top: 24px; color: #75685c; font-size: .8rem; text-align: center; }
    .leaflet-popup-content a { font-weight: 850; }
    @media (max-width: 700px) {
      .stats-3 .stat { padding: 10px; }
      .stats-3 .stat strong { font-size: 1.15rem; }
      .hero { display: block; padding: 22px 18px; }
      .hero-heading { display: contents; }
      .hero-summary { display: none; }
      /* スマホは見出しのすぐ下に横一列。hero-heading は display: contents なので並べ替えられる */
      .prefecture-hero { display: flex; flex-direction: column; }
      .prefecture-hero .hero-side { order: 1; }
      .prefecture-hero .hero-main { order: 2; }
      .hero-photos, .hero-photos[data-count="1"] {
        grid-template-columns: repeat(4, minmax(0, 72px)); gap: 8px;
      }
      .hero-photos[data-count="3"] > a:first-child { grid-column: auto; width: auto; justify-self: stretch; }
      .hero-photos a { border-width: 3px; }
      .hero-actions { display: grid; grid-template-columns: 1fr 1fr; }
      /* 設置済みの県はボタンが「地図で探す」1つだけなので、幅いっぱいにする */
      .hero-actions > .button:only-child { grid-column: 1 / -1; }
      .hero-actions .button { justify-content: center; padding: 0 12px; text-align: center; }
      .hero-actions .button.primary { grid-column: 1 / -1; }
      .section-heading-row { display: block; }
      .section-heading-row p { margin-top: 4px; }
      .photo-inventory { grid-template-columns: minmax(0, 1fr) auto; }
      .coverage-meter { grid-column: 1 / -1; grid-row: 2; }
      .photo-showcase-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .contribution-panel { grid-template-columns: 1fr; }
      .contribution-grid { grid-template-columns: 1fr; }
      .journey-steps { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .manhole-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      #prefecture-map { height: 360px; }
      section { padding: 16px; }
    }
    /* iPhone SE(第1世代) 級の幅では2列タイル内に操作を横並びで置けず、
       「地図で開 / く」と折り返していたので、ここだけ縦に積む。 */
    @media (max-width: 360px) {
      .manhole-actions { grid-auto-flow: row; }
      .manhole-actions a + a { border-top: 1px solid #ece4d7; border-left: 0; }
    }
"""


def with_map_tiles(map_points: list[dict]) -> list[dict]:
    """地図の点に丸い写真アイコンの URL（tile_url）を付ける。既に付いている点はそのまま。

    県・市区町村・旅・特集・多言語の地図はすべてこれを通す。凡例もこの結果から作るので、地図と食い違わない。
    """
    image_dir = ROOT / "dataset" / "manhole" / "image"
    return [
        point if "tile_url" in point else {**point, "tile_url": map_tile_url(point, image_dir)}
        for point in map_points
    ]


# 凡例に載せる形の並び。写真アイコン（clip）は見れば分かるので載せない
MAP_LEGEND_STATES = ("has-photo", "needs-photo", "preinstall")
MAP_LEGEND_LABELS = {"has-photo": "投稿写真あり", "needs-photo": "写真募集中", "preinstall": "設置予定"}


def map_legend_html(
    map_points: list[dict],
    labels: dict[str, str] = MAP_LEGEND_LABELS,
    aria_label: str = "地図の凡例",
) -> str:
    """地図に実際に描く形だけを並べた凡例。写真はあるが切り抜きがまだ無い地点だけ、緑の点として残る。"""
    states = {
        "preinstall" if point.get("is_preinstall")
        else "clip" if point.get("tile_url")
        else ("has-photo" if point.get("photo_url") else "needs-photo")
        for point in with_map_tiles(map_points)
    }
    items = "".join(
        f'<span><i class="legend-dot {state}"></i>{escape(labels[state])}</span>'
        for state in MAP_LEGEND_STATES
        if state in states
    )
    return f'<div class="map-legend" aria-label="{escape_attr(aria_label)}">{items}</div>' if items else ""


def _map_script(
    map_points: list[dict],
    campaign_params: str,
    event_prefix: str = "prefecture",
    track_fn: str = "trackPrefectureEvent",
    *, experiment: bool = False,
) -> str:
    """設置マップ（Leaflet）の初期化。地図要素の id は `prefecture-map` で共通。

    市区町村ページも同じ地図を出すので、イベント名の接頭辞と送信関数の名前だけを差し替えられる。
    """
    # 呼び出し元が凡例用に付けた tile_url はそのまま使い、無ければ同じ規則で付ける
    map_points = with_map_tiles(map_points)
    direction = (
        "document.documentElement.dataset.prefVariant === 'b' && !point.is_preinstall"
        " ? 'https://www.google.com/maps/dir/?api=1&destination=' + point.lat + '%2C' + point.lng : "
        if experiment else ""
    )
    return f"""  <script>
    const points = {json_for_script(map_points)};
    const campaignParams = {json_for_script(campaign_params)};
    const mapElement = document.getElementById('prefecture-map');
    if (!mapElement) {{
      /* ポケふたが無い県では地図セクション自体を出していない */
    }} else if (!points.length) {{
      mapElement.textContent = '現在、表示できる設置地点はありません。';
    }} else {{
      const map = L.map(mapElement, {{ scrollWheelZoom: false }});
      L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap contributors'
      }}).addTo(map);
      const bounds = [];
      const pins = new Map();
      points.forEach(function(point) {{
        const latlng = [point.lat, point.lng];
        bounds.push(latlng);
        const pokemon = point.pokemons.join('・') || 'ポケモン';
        const detailUrl = '/manholes/' + encodeURIComponent(point.id) + '/';
        const markerClass = point.is_preinstall
          ? 'preinstall'
          : (point.photo_url ? 'has-photo' : 'needs-photo');
        const photoState = point.is_preinstall
          ? 'preinstall'
          : (point.photo_url ? 'has_photo' : 'missing');
        const googleMapsUrl = {direction}'https://www.google.com/maps/search/?api=1&query=' + point.lat + ',' + point.lng;
        // Android で Google マップのピンに出す名前（assets/geo-link.js）。manhole_records.geo_label と同じ形
        const geoName = String(point.name || '').replace('/', ' ');
        const geoLabel = ['ポケふた', point.pokemons.some(function(p) {{ return geoName.indexOf(p) >= 0; }})
          ? '' : point.pokemons.join('・'), geoName].filter(Boolean).join(' ');
        // 県ページは仮番号の蓋の投稿先を渡す。市区町村・trip・特集の地図は渡さないので従来の投稿先
        const uploadUrl = point.upload_url || ('https://pokefuta.com/upload?manhole_id=' +
          encodeURIComponent(point.id) + '&' + campaignParams);
        const photoHtml = point.is_preinstall
          ? '<div class="map-popup-preinstall">設置予定のポケふたです。設置後に写真を投稿できます。</div>'
          : (point.photo_url
            ? '<img src="' + escapeHtml(point.photo_url) + '" alt="' +
              escapeHtml(point.name) + 'のポケふた投稿写真" ' +
              'loading="lazy" decoding="async" width="320" height="240">'
            : '<div class="map-popup-photo-missing">このポケふたは写真募集中です</div>');
        const uploadHtml = point.is_preinstall
          ? ''
          : '<a class="upload" href="' + escapeHtml(uploadUrl) +
            '" data-track="{event_prefix}_photo_upload_start" data-destination="upload" ' +
            'data-content-id="' + escapeHtml(point.id) +
            '" data-surface="map_popup" data-photo-state="' + photoState + '">写真投稿</a>';
        const popupHtml = '<div class="map-popup"><strong>' +
          escapeHtml(point.name) + '</strong><br>' +
          escapeHtml(pokemon) + photoHtml + '<div class="map-popup-actions' +
          (point.is_preinstall ? ' preinstall-actions' : '') + '">' +
          '<a href="' + detailUrl + '" data-track="{event_prefix}_manhole_click" ' +
          'data-destination="' + escapeHtml(point.id) + '" data-content-id="' + escapeHtml(point.id) +
          '" data-surface="map_popup">詳細</a>' +
          '<a href="' + escapeHtml(googleMapsUrl) +
          '" target="_blank" rel="noopener noreferrer" data-geo-label="' +
          escapeHtml(geoLabel) + '" ' +
          'data-track="{event_prefix}_google_maps_click" data-destination="google_maps" ' +
          'data-content-id="' + escapeHtml(point.id) + '" data-surface="map_popup">経路案内</a>' +
          uploadHtml + '</div></div>';
        // 旅ページは回る順番の番号をピンに重ねる（order が無い県・市のページは今まで通り）
        const orderBadge = point.order
          ? '<span class="map-order" aria-hidden="true">' + point.order + '</span>'
          : '';
        const marker = L.marker(latlng, {{
          title: (point.order ? point.order + '番目 ' : '') + point.name + 'のポケふた',
          alt: point.name + 'のポケふた・' +
            (point.is_preinstall
              ? '設置予定'
              : (point.photo_url ? '投稿写真あり' : '写真募集中')),
          icon: point.tile_url
            ? L.divIcon({{
              className: '',
              html: '<div class="prefecture-marker clip"><img src="' +
                escapeHtml(point.tile_url) + '" alt="' + escapeHtml(point.name + 'のポケふた') +
                '" decoding="async" width="44" height="44"></div>' + orderBadge,
              iconSize: [44, 44],
              iconAnchor: [22, 22],
              popupAnchor: [0, -21]
            }})
            : L.divIcon({{
              className: '',
              html: '<div class="prefecture-marker ' + markerClass + '"></div>' + orderBadge,
              iconSize: [28, 34],
              iconAnchor: [14, 31],
              popupAnchor: [0, -30]
            }})
        }}).addTo(map).bindPopup(popupHtml, {{ maxWidth: 300 }});
        pins.set(point.id, marker);
        marker.on('click', function() {{
          {track_fn}('{event_prefix}_map_pin_click', {{
            surface: '{event_prefix}_map',
            content_id: point.id,
            photo_state: photoState
          }});
        }});
      }});
      mapElement.prefectureView = {{ map, points, pins }};
      if (bounds.length === 1) map.setView(bounds[0], 13);
      else map.fitBounds(bounds, {{ padding: [28, 28], maxZoom: 13 }});
      let mapInteractionSent = false;
      function reportMapInteraction(interaction) {{
        if (mapInteractionSent) return;
        mapInteractionSent = true;
        {track_fn}('{event_prefix}_map_interaction', {{ surface: '{event_prefix}_map', interaction: interaction }});
      }}
      mapElement.addEventListener('pointerdown', function() {{ reportMapInteraction('pointer'); }}, {{ once: true }});
      mapElement.addEventListener('keydown', function() {{ reportMapInteraction('keyboard'); }}, {{ once: true }});
    }}
    function escapeHtml(value) {{
      return String(value).replace(/[&<>"']/g, function(char) {{
        return {{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[char];
      }});
    }}
  </script>"""


def build_page(
    prefecture: str,
    slug: str,
    records: list[dict],
    rank: int | None,
    pokemon_slugs: dict[str, str],
    trivia_entry: dict | None,
    events: list[dict] | None = None,
    photos: dict[str, dict] | None = None,
    empty_prefectures: set[str] | None = None,
    visit_guide: dict | None = None,
    all_records: list[dict] | None = None,
    municipality_paths: dict[str, str] | None = None,
    coverage: PrefectureCoverage | None = None,
    complete: list[str] | None = None,
    durations: dict | None = None,
    trips: list[tuple[str, str, int, str]] | None = None,
    design_posts: list[dict] | None = None,
    wanted: dict | None = None,
    parks: list[dict] | None = None,
    park_total: int = 0,
    design_tag_groups: dict[str, dict] | None = None,
    *, experiment: bool = False,
) -> str:
    """parks: この県のポケモン公園（pokemon_parks.load_parks の県の分）。park_total は全国の数。"""
    photos = photos or {}
    count = len(records)
    installed_records = [
        record for record in records if record.get("installed") is not False
    ]
    installed_count = len(installed_records)
    canonical = f"{BASE_URL}/prefectures/{slug}/"
    nearest = [] if count else _nearest_pokefuta(prefecture, all_records)
    # 写真データにあっても画像を取り込めていない蓋はページに写真が出ないので数えない
    photo_entries = _photo_entries(records, photos)
    photo_count = len(photo_entries)
    # 写真欄は設置済みの蓋だけを出すので、代表写真も設置済みから選ぶ
    cover_url = _cover_photo_url(
        [(record, photo) for record, photo in photo_entries if record.get("installed") is not False]
    )
    og_image = cover_url or OG_IMAGE
    date_modified = _date_modified(records, photo_entries)
    title, description, h1 = _prefecture_seo(prefecture, count, records, nearest, photo_count)
    duration_seo = _duration_seo(prefecture, count, installed_records, durations, trips)
    if duration_seo:
        title, lead = duration_seo
        description = lead + description
    rank_label = f"全国{rank}位" if rank else "現在未設置"
    pending = [str(place["city"]) for place in (wanted or {}).get("places") or []]
    hero_intro = _hero_intro(
        prefecture, count, trivia_entry, coverage, complete,
        records=records, photo_count=photo_count, pending=pending,
    )
    headline_event = _headline_event(events)
    if headline_event:
        # 見出しは数か月出るので、「10月に新しく5枚」のような時点に依る書き方を避け、枚数は {count}・
        # {installed_count}・{planned_count} でデータから入れられるようにする
        counts = {
            "count": count,
            "installed_count": installed_count,
            "planned_count": count - installed_count,
        }
        headline = str(headline_event["headline"]).strip().format(**counts)
        if headline_event.get("headline_title"):
            title = str(headline_event["headline_title"]).format(**counts)
        description = headline + description
        hero_intro = headline + hero_intro
    hero_photos_html = _hero_photos(records)
    affiliate_card_html = _affiliate_card_html(prefecture, slug, records)
    official_url = _prefecture_official_url(records)
    official_cta = (
        f'<a class="inline-link official-link" href="{escape_attr(official_url)}" target="_blank" '
        f'rel="noopener noreferrer" data-track="prefecture_official_click" '
        f'data-destination="prefecture_official">{escape(prefecture)}公式を見る</a>'
        if official_url else ""
    )
    map_points = [
        {
            "id": str(record.get("id", "")),
            # 設置前の蓋は投稿導線を出さないので URL も持たせない
            "upload_url": (
                upload_url(str(record.get("id", "")), slug, provisional=bool(record.get("provisional")))
                if record.get("installed") is not False else ""
            ),
            "lat": record.get("lat"),
            "lng": record.get("lng"),
            "name": manhole_name(record),
            "pokemons": clean_pokemons(record),
            "is_preinstall": record.get("installed") is False,
            "photo_url": (
                _photo_asset_url(
                    record, photos.get(str(record.get("id", "")), {})
                )
                if record.get("installed") is not False
                and str(record.get("id", "")) in photos
                else ""
            ),
        }
        for record in records
        if isinstance(record.get("lat"), (int, float))
        and isinstance(record.get("lng"), (int, float))
    ]
    # 写真のあるピンは一覧のタイルと同じ蓋の切り抜き（_lid）を丸く出す。
    # 色の点と凡例を読み合わせなくても、地図上でどの蓋かが分かる
    map_points = with_map_tiles(map_points)
    legend_html = map_legend_html(map_points)
    pokemon_html = _pokemon_cards(records, pokemon_slugs)
    manhole_html = _manhole_cards(records, photos, slug)
    installed_records = [r for r in records if r.get("installed") is not False]
    _, unphotographed_installed = _split_photographed(installed_records, photos)
    # 全点に写真がそろった県では「現地写真」欄を出さない。すぐ下の一覧の
    # タイルが同じ投稿写真の蓋の切り抜きで、同じ写真の並びが2つ続いていた
    photo_section_html = (
        "" if installed_records and not unphotographed_installed
        else f"""<section id="prefecture-photos" aria-labelledby="photo-heading">
      <div class="section-heading-row">
        <h2 id="photo-heading">{escape(prefecture)}の現地写真</h2>
        <p>写真は場所選びの参考に。クリックするとマンホール詳細を確認できます。</p>
      </div>
      {_photo_section(prefecture, slug, records, photos)}
    </section>

    """
    )
    trivia_html = _trivia_html(prefecture, trivia_entry, count, pending)
    events_html = _events_html(events) + _parks_html(prefecture, parks, park_total)
    wanted_html = _wanted_html(prefecture, slug, wanted)
    related_html = _related_prefectures(prefecture, empty_prefectures)
    design_html = _design_manhole_section(prefecture, slug, design_posts, design_tag_groups)
    duration_html = _visit_duration_html(prefecture, records, durations)
    visit_guide_html = _visit_guide_html(records, visit_guide)
    coverage_text = "" if visit_guide_html else _coverage_text(prefecture, coverage, pending)
    guide_html = visit_guide_html or _municipality_guide(prefecture, records, municipality_paths, coverage_text)
    trip_links = _trip_links_html(prefecture, trips, duration_html)
    municipality_guide_html = duration_html + trip_links + guide_html
    coverage_html = _coverage_html(prefecture, count, coverage, complete or [], municipality_paths, pending)
    # 市町村の数は「市町村別の設置枚数」の説明に入れたので、同じ内容の段を重ねない
    if coverage_text and guide_html:
        coverage_html = ""
    # 1市町村だけの県で「市町村別の設置枚数」が既に出ているなら、同じことを2回言わない
    # （「県内43市町村のうち指宿市だけ」はヒーローの導入に入っている）
    if coverage and coverage.covered == 1 and not coverage.is_complete and municipality_guide_html:
        coverage_html = ""
    # 市区町村ページへのリンクが上の案内に入っていなければ、入口を別に置く
    if municipality_paths and "/municipalities/" not in municipality_guide_html + coverage_html:
        municipality_guide_html += _municipality_pages_html(prefecture, records, municipality_paths)
    municipality_guide_html += coverage_html
    visits_url = _visits_url(slug)
    nearby_url = _nearby_url(slug)
    if installed_count:
        # 「投稿するポケふたを選ぶ」は同じページの一覧へ飛ぶだけで、数枚の県では
        # 意味が薄い。写真は一覧のカード（写真を追加）から入れる。
        # 「訪問記録を開く」は県ページ利用者の1.6%しか押さず（28日・2026-11）、
        # 下の「記録して、次のポケふたへ」に同じ導線があるので、ヒーローは地図だけにする。
        hero_actions_html = (
            '<a class="button primary" href="#prefecture-map" '
            'data-track="prefecture_map_click" '
            'data-destination="prefecture_map">地図で探す</a>'
        )
        hero_note = ""
        journey_html = f"""
    <section class="journey-loop" aria-labelledby="journey-heading">
      <h2 id="journey-heading">記録して、次のポケふたへ</h2>
      <div class="journey-steps" aria-label="継続して楽しむ流れ">
        <div class="journey-step"><span>STEP 1</span>地図で見つける</div>
        <div class="journey-step"><span>STEP 2</span>現地を訪れる</div>
        <div class="journey-step"><span>STEP 3</span>写真で記録する</div>
        <div class="journey-step"><span>STEP 4</span>未訪問を探す</div>
      </div>
      <div class="journey-actions">
        <a class="button primary" href="{escape_attr(visits_url)}"
          data-track="prefecture_visit_cta_click" data-destination="pokefuta_visits">スタンプ帳で進捗を見る</a>
        <a class="button tertiary" href="{escape_attr(nearby_url)}"
          data-track="prefecture_nearby_click" data-destination="pokefuta_nearby">近くの未訪問を探す</a>
      </div>
    </section>"""
    elif count:
        hero_actions_html = (
            '<a class="button primary" href="#prefecture-map" '
            'data-track="prefecture_map_click" '
            'data-destination="prefecture_map">設置予定地を地図で見る</a>'
            '<a class="button tertiary" href="/summary/" '
            'data-track="prefecture_summary_click" '
            'data-destination="summary">全国のポケふたを見る</a>'
        )
        hero_note = "設置後に写真投稿を受け付けます。予定地と設置時期は詳細ページで確認できます。"
        journey_html = f"""
    <section class="journey-loop" aria-labelledby="journey-heading">
      <h2 id="journey-heading">設置予定を確認して、次の行き先を探す</h2>
      <p>設置予定地は地図で確認できます。設置を待つ間は、全国一覧や現在地周辺からポケふた巡りを始められます。</p>
      <div class="journey-actions">
        <a class="button primary" href="#prefecture-map"
          data-track="prefecture_map_click" data-destination="prefecture_map">設置予定地を見る</a>
        <a class="button tertiary" href="{escape_attr(nearby_url)}"
          data-track="prefecture_nearby_click" data-destination="pokefuta_nearby">現在地の近くから探す</a>
      </div>
    </section>"""
    else:
        hero_actions_html = (
            '<a class="button primary" href="/summary/" '
            'data-track="prefecture_summary_click" '
            'data-destination="summary">全国のポケふたを見る</a>'
            f'<a class="button tertiary" href="{escape_attr(nearby_url)}" '
            'data-track="prefecture_nearby_click" '
            'data-destination="pokefuta_nearby">現在地の近くから探す</a>'
        )
        hero_note = "新しい設置情報が入り次第、地図・写真・投稿先をこのページへ追加します。"
        journey_html = f"""
    <section class="journey-loop" aria-labelledby="journey-heading">
      <h2 id="journey-heading">全国のポケふたから次の行き先を探す</h2>
      <p>この都道府県の設置情報を待つ間も、全国一覧や現在地周辺からポケふた巡りを始められます。</p>
      <div class="journey-actions">
        <a class="button primary" href="/summary/"
          data-track="prefecture_summary_click" data-destination="summary">全国のポケふた一覧</a>
        <a class="button tertiary" href="{escape_attr(nearby_url)}"
          data-track="prefecture_nearby_click" data-destination="pokefuta_nearby">現在地の近くから探す</a>
      </div>
    </section>"""
    map_empty_class = " map-empty" if not map_points else ""
    coverage_stat_html = (
        '<div class="stat"><span>設置市町村</span>'
        f'<strong>{coverage.covered}/{coverage.total}</strong>'
        f'<small>{"全市町村に設置" if coverage.is_complete else f"{coverage.percent}%"}</small></div>'
        if coverage and coverage.covered and count else ""
    )

    # ポケふたが1枚も無い県のページは、8セクション中7つが「未設置」の言い換えに
    # なっていた（地図は空、写真は空、一覧は空、ポケモンは空、トリビアも未設置文）。
    # 実測ではこの5県（群馬・山梨・広島・熊本・大分）が engagementRate ワースト5で、
    # 0.28〜0.41（/prefectures 全体は 0.753）、滞在 13〜45秒。
    # 検索から来た人を空セクションで埋めず、実際に行ける場所（近隣県・全国・現在地）
    # だけを上に出す。設置予定レコードがある県は地図が意味を持つので対象外。
    related_section_html = (
        f"""    <section aria-labelledby="related-heading">
      <h2 id="related-heading">近くの都道府県から探す</h2>
      {related_html}
    </section>"""
        if related_html
        else ""
    )

    if records:
        # 地図をヒーローのすぐ下に置く。県ページで押されるのは地図のピン（利用者の38%）と
        # そこからの経路案内なので、1画面目に地図が見えるようにする。市町村の案内は地図の後ろ
        main_sections_html = f"""    <section aria-labelledby="map-heading">
      <div class="section-heading-row">
        <h2 id="map-heading">{escape(prefecture)}の設置マップ</h2>
        <p>ピンから詳細・行き方へ。設置済みのポケふたは写真投稿にも進めます。</p>
      </div>
      <div class="map-toolbar">
        {legend_html}
        <a class="nearby-link" href="{escape_attr(nearby_url)}"
          data-track="prefecture_nearby_click" data-destination="pokefuta_nearby">現在地の近くから探す</a>
      </div>
      <div id="prefecture-map" class="{map_empty_class.strip()}"></div>
      <p class="map-note">地図はドラッグとピンチ操作に対応。スクロール中の誤操作を防ぐため、マウスホイール拡大は無効です。</p>
    </section>

    {wanted_html}{municipality_guide_html}

    <!-- adsense:prefecture -->

    {photo_section_html}{events_html}<section class="trivia-card" aria-labelledby="trivia-heading">
      <span class="trivia-kicker">まず知りたい</span>
      <h2 id="trivia-heading">{escape(prefecture)}のポケふたトリビア</h2>
      {trivia_html}
    </section>

    {affiliate_card_html}

    <section id="manhole-list" aria-labelledby="manhole-heading">
      <div class="section-heading-row">
        <h2 id="manhole-heading">{escape(prefecture)}のマンホール一覧</h2>
        <p>訪れたポケふたを選び、写真を記録できます。</p>
      </div>
      <div class="manhole-grid">{manhole_html}</div>
    </section>

    {journey_html}

    <section aria-labelledby="pokemon-heading">
      <h2 id="pokemon-heading">{escape(prefecture)}で会えるポケモン</h2>
      <div class="pokemon-grid">{pokemon_html}</div>
    </section>
{design_html}
{related_section_html}"""
    else:
        main_sections_html = f"""    {wanted_html}{_nearest_pokefuta_html(prefecture, nearest)}

    <!-- adsense:prefecture -->

{events_html}{design_html}{related_section_html}

    {journey_html}"""
    json_ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "description": description,
        "url": canonical,
        "isPartOf": {"@type": "WebSite", "name": "ポケふた図鑑", "url": BASE_URL},
        "breadcrumb": {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "ポケふた図鑑", "item": f"{BASE_URL}/"},
                {"@type": "ListItem", "position": 2, "name": "都道府県一覧", "item": f"{BASE_URL}/prefectures/"},
                {"@type": "ListItem", "position": 3, "name": prefecture, "item": canonical},
            ],
        },
    }
    if cover_url:
        json_ld["primaryImageOfPage"] = {"@type": "ImageObject", "url": cover_url}
        json_ld["image"] = cover_url
    if date_modified:
        json_ld["dateModified"] = date_modified

    html = f"""<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}｜ポケふた図鑑</title>
  <meta name="description" content="{escape_attr(description)}">
  <meta name="robots" content="index,follow,max-image-preview:large">
  <meta property="og:type" content="website">
  <meta property="og:locale" content="ja_JP">
  {og_site_name("ja_JP")}
  <meta property="og:title" content="{escape_attr(title)}">
  <meta property="og:description" content="{escape_attr(description)}">
  <meta property="og:url" content="{escape_attr(canonical)}">
  <meta property="og:image" content="{escape_attr(og_image)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{escape_attr(title)}">
  <meta name="twitter:description" content="{escape_attr(description)}">
  <meta name="twitter:image" content="{escape_attr(og_image)}">
  <link rel="canonical" href="{escape_attr(canonical)}">
  {hreflang_links(f"prefectures/{slug}/")}
  <link rel="icon" href="/assets/pokefuta-marker.svg" type="image/svg+xml">
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
    integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="">
  <script type="application/ld+json">{json_for_script(json_ld)}</script>
  <style>
{PAGE_CSS}{rakuten.CARD_CSS if affiliate_card_html else ""}  </style>
</head>
<body>
  <main class="page">
    <nav class="breadcrumb" aria-label="パンくず">
      <a href="/">ポケふた図鑑</a><span>›</span>
      <a href="/prefectures/">都道府県一覧</a><span>›</span>
      <span>{escape(prefecture)}</span>
    </nav>
    <script data-pref="{escape_attr(prefecture)}">
      (() => {{
        const key = 'pokefuta:trip-preview:v1';
        const anchor = document.currentScript;
        let frame;
        function syncPreview() {{
          let enabled = false;
          try {{
            const atlas = {json_for_script(bool(installed_count))} && localStorage.getItem('pokefuta:atlas:v1') === 'on';
            enabled = !atlas && localStorage.getItem(key) === 'on';
          }} catch {{}}
          if (!enabled) {{
            frame?.remove();
            frame = null;
          }} else if (!frame) {{
            frame = document.createElement('iframe');
            frame.title = '旅行プランナー（プレビュー）';
            frame.style.cssText = 'display:block;width:100%;border:0;height:0';
            frame.src = '/trip/preview/#' + encodeURIComponent(anchor.dataset.pref);
            anchor.after(frame);
          }}
        }}
        window.addEventListener('pageshow', syncPreview);
        window.addEventListener('storage', syncPreview);
        syncPreview();
      }})();
    </script>
    <header class="hero prefecture-hero">
      <div class="hero-heading">
        <p class="hero-kicker">都道府県別 ポケふたガイド</p>
        <h1>{escape(h1)}</h1>
      </div>
      <div class="hero-main">
        <p>{escape(hero_intro)}</p>
        <div class="{"stats stats-3" if coverage_stat_html else "stats"}" aria-label="{escape_attr(prefecture)}の集計">
          <div class="stat"><span>設置枚数</span><strong>{count}枚</strong></div>
          <div class="stat"><span>全国順位</span><strong>{escape(rank_label)}</strong></div>
          {coverage_stat_html}
        </div>
        <div class="hero-actions">
          {hero_actions_html}
        </div>
        {f'<p class="hero-note">{escape(hero_note)}</p>' if hero_note else ""}
      </div>
      {f'<div class="hero-side">{hero_photos_html}</div>' if hero_photos_html else ""}
    </header>

{main_sections_html}
    <footer>{f'<p class="footer-official">{official_cta}</p>' if official_cta else ""}<a href="/summary/">全国のポケふた一覧へ戻る</a></footer>
  </main>
  <script src="/assets/analytics.js?v=20261018a"></script>
  <script>
    window.PokefutaAnalytics.init({{
      'page_path': '/prefectures/' + {json_for_script(slug)} + '/',
      site_type: 'map',
      page_type: 'prefecture',
      prefecture: {json_for_script(slug)}
    }});
    const prefectureEventDefaults = {{
      event_category: 'prefecture_growth',
      surface: 'prefecture_page',
      prefecture: {json_for_script(slug)},
      prefecture_name: {json_for_script(prefecture)}
    }};
    function trackPrefectureEvent(name, params) {{
      window.PokefutaAnalytics.trackEvent(name, Object.assign({{}}, prefectureEventDefaults, params || {{}}));
    }}
    window.PokefutaAnalytics.bindClickTracking(prefectureEventDefaults, {{ detail: true }});
    const sentScrollDepths = new Set();
    function reportScrollDepth() {{
      const scrollable = document.documentElement.scrollHeight - window.innerHeight;
      if (scrollable <= 0) return;
      const depth = Math.round(window.scrollY / scrollable * 100);
      [50, 90].forEach(function(threshold) {{
        if (depth >= threshold && !sentScrollDepths.has(threshold)) {{
          sentScrollDepths.add(threshold);
          trackPrefectureEvent('prefecture_scroll_depth', {{ percent_scrolled: threshold }});
        }}
      }});
      if (sentScrollDepths.size === 2) {{
        window.removeEventListener('scroll', reportScrollDepth);
      }}
    }}
    window.addEventListener('scroll', reportScrollDepth, {{ passive: true }});
  </script>
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
    integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
{_map_script(map_points, campaign_params(slug), experiment=experiment and bool(installed_count))}
{_atlas_loader(prefecture) if installed_count else ""}
</body>
</html>
"""
    if experiment and installed_count:
        places = {str(r.get("id", "")): coverage_name(r) for r in installed_records}
        next_stops = {} if duration_html or trip_links or visit_guide_html else _next_stops(installed_records)
        return _experiment_page(
            html, "detail", {"places": places, "nearby": next_stops}, _list_breakdown(installed_records),
        )
    return html


def generate_all(
    records: list[dict],
    pokemon_slugs: dict[str, str],
    trivia: dict[str, dict],
    output_dir: Path,
    events: dict[str, list[dict]] | None = None,
    photos: dict[str, dict] | None = None,
    visit_guides: dict[str, dict] | None = None,
    durations: dict | None = None,
    trips: dict[str, list[tuple[str, str, int, str]]] | None = None,
    design_posts: dict[str, list[dict]] | None = None,
    wanted: dict[str, dict] | None = None,
    oshi: dict[str, dict] | None = None,
    parks: list[dict] | None = None,
    design_tag_groups: dict[str, dict] | None = None,
    *, experiment: str = "off",
) -> int:
    photos = photos or {}
    parks_by_pref: dict[str, list[dict]] = {}
    for park in parks or []:
        parks_by_pref.setdefault(park.get("pref_name", ""), []).append(park)
    records_by_pref = {pref: [] for pref in PREFECTURE_ORDER}
    for record in records:
        prefecture = record.get("prefecture", "")
        if prefecture in records_by_pref:
            records_by_pref[prefecture].append(record)
    rankings = build_rankings(records)
    empty_prefectures = {
        pref for pref, items in records_by_pref.items() if not items
    }
    coverage = prefecture_coverage(records)
    complete = complete_prefectures(coverage)
    paths_by_pref: dict[str, dict[str, str]] = {}
    for (prefecture, name), path in municipality_page_paths(records).items():
        paths_by_pref.setdefault(prefecture, {})[name] = path
    for prefecture, slug in PREFECTURES:
        out_dir = output_dir / slug
        out_dir.mkdir(parents=True, exist_ok=True)
        html = build_page(
            prefecture,
            slug,
            records_by_pref[prefecture],
            rankings[prefecture],
            pokemon_slugs,
            trivia.get(prefecture),
            (events or {}).get(prefecture),
            photos,
            empty_prefectures,
            (visit_guides or {}).get(prefecture),
            records,
            paths_by_pref.get(prefecture),
            coverage[prefecture],
            complete,
            durations,
            (trips or {}).get(prefecture),
            (design_posts or {}).get(prefecture),
            (wanted or {}).get(prefecture),
            parks_by_pref.get(prefecture),
            len(parks or []),
            design_tag_groups,
            experiment=experiment == "detail",
        )
        (out_dir / "index.html").write_text(html, encoding="utf-8")
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "index.html").write_text(
        build_index_page(
            records_by_pref, photos, trivia, events, pokemon_slugs, oshi, experiment=experiment == "index",
        ), encoding="utf-8"
    )
    (output_dir / "atlas.json").write_text(
        json_for_script(_atlas_rows(records_by_pref, oshi, pokemon_slugs)), encoding="utf-8",
    )
    return len(PREFECTURES)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manholes", type=Path, default=DEFAULT_MANHOLES)
    parser.add_argument("--pokemon", type=Path, default=DEFAULT_POKEMON)
    parser.add_argument("--photos", type=Path, default=DEFAULT_PHOTOS)
    parser.add_argument("--trivia", type=Path, default=DEFAULT_TRIVIA)
    parser.add_argument("--events", type=Path, default=DEFAULT_EVENTS)
    parser.add_argument("--guides", type=Path, default=DEFAULT_GUIDES)
    parser.add_argument("--oshi", type=Path, default=DEFAULT_OSHI)
    parser.add_argument("--durations", type=Path, default=DEFAULT_DURATIONS)
    parser.add_argument("--design-manholes", type=Path, default=DEFAULT_DESIGN_MANHOLES)
    parser.add_argument("--wanted", type=Path, default=ROOT / "dataset" / "provisional_wanted.json")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--experiment", choices=("off", "index", "detail"), default=active_experiment(datetime.now(JST)))
    return parser.parse_args()


def _trips_by_prefecture(records: list[dict], durations: dict) -> dict[str, list[tuple[str, str, int, str]]]:
    """県 → その県の /trip/ エリア（名前, パス, 枚数, かかる時間の目安）。"""
    # generate_trip_pages はこのモジュールを import するので、ここで遅れて読む
    try:
        from apps.scraper.generate_trip_pages import trip_summaries
        from apps.scraper.visit_durations import load_trip_areas, trip_path
    except ModuleNotFoundError as exc:
        if exc.name != "apps":
            raise
        from generate_trip_pages import trip_summaries
        from visit_durations import load_trip_areas, trip_path
    areas = load_trip_areas()
    pref_of = {trip_path(a): a["prefecture"] for a in areas}
    out: dict[str, list[tuple[str, str, int, str]]] = {}
    for item in trip_summaries(records, areas, durations):
        out.setdefault(pref_of[item[1]], []).append(item)
    return out


def main() -> int:
    args = parse_args()
    records = load_records(args.manholes)
    # 公開する母数（43県）の前提を、ページを作る前に確かめる。ある県が
    # まるごと取りこぼされると、黙って母数から外れてコンプリート率が
    # 上がったように見えるので、気づけるようにここで止める。generate_all()
    # ではなく main() に置くのは、合成データで generate_all() を呼ぶ
    # デプロイ契約テストを巻き込まないため。
    records_by_pref: dict[str, list[dict]] = {}
    for record in records:
        if record.get("status", "active") == "active":
            records_by_pref.setdefault(record.get("prefecture", ""), []).append(record)
    verify_known_empty(records_by_pref, PREFECTURE_ORDER)
    pokemon_slugs = load_pokemon_slugs(args.pokemon)
    photos = load_photos(args.photos)
    trivia = load_trivia(args.trivia)
    events = load_events(args.events)
    visit_guides = load_visit_guides(args.guides)
    durations = load_durations(args.durations)
    tags_by_post, design_tag_groups = load_design_tags(args.design_manholes)
    count = generate_all(
        records, pokemon_slugs, trivia, args.output, events, photos, visit_guides,
        durations, _trips_by_prefecture(records, durations),
        load_design_posts(args.design_manholes, tags_by_post),
        wanted_places(load_wanted(args.wanted), records),
        load_oshi(args.oshi),
        pokemon_parks.load_parks(),
        design_tag_groups,
        experiment=args.experiment,
    )
    print(
        f"[generate_prefecture_pages] wrote {count} pages to "
        f"{args.output.relative_to(ROOT) if args.output.is_relative_to(ROOT) else args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
