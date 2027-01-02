#!/usr/bin/env python3
"""市区町村ページ（/municipalities/<県slug>/<市区町村slug>/）とランキング（/municipalities/）を生成する。

対象の決め方は municipalities.py（県の全数を1自治体が占める場合は県ページと同じ内容に
なるので作らない）。見た目・カード・写真・地図は都道府県ページの部品をそのまま使い、
市区町村ページにしかない中身は次の2つ:

- 直線距離で近い順に結んだ「巡る順番」と、その順で開く Google マップのルート
- 県内・全国の中での位置（「都内13枚のうち6枚」「市区町村別で全国2位」）
"""

from __future__ import annotations

import argparse
import itertools
import math
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

try:
    from apps.scraper.site_names import og_site_name
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from site_names import og_site_name

try:
    from apps.scraper import generate_prefecture_pages as pref
    from apps.scraper import rakuten_affiliate as rakuten
    from apps.scraper.manhole_records import (
        clean_pokemons,
        distance_km,
        guide_stop_name,
        load_photos,
        load_pokemon_slugs,
        load_records,
        manhole_name,
    )
    from apps.scraper.page_html import (
        BASE_URL,
        OG_IMAGE,
        campaign_params,
        escape_attr,
        json_for_script,
    )
    from apps.scraper.municipalities import (
        MIN_MANHOLES,
        RANKING_MIN_MANHOLES,
        Municipality,
        PrefectureCoverage,
        build_municipalities,
        complete_prefectures,
        load_slugs,
        missing_slugs,
        prefecture_coverage,
    )
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    import generate_prefecture_pages as pref
    import rakuten_affiliate as rakuten
    from manhole_records import (
        clean_pokemons,
        distance_km,
        guide_stop_name,
        load_photos,
        load_pokemon_slugs,
        load_records,
        manhole_name,
    )
    from page_html import (
        BASE_URL,
        OG_IMAGE,
        campaign_params,
        escape_attr,
        json_for_script,
    )
    from municipalities import (
        MIN_MANHOLES,
        RANKING_MIN_MANHOLES,
        Municipality,
        PrefectureCoverage,
        build_municipalities,
        complete_prefectures,
        load_slugs,
        missing_slugs,
        prefecture_coverage,
    )

try:
    from apps.scraper.visit_durations import (
        DEFAULT_DURATIONS, duration_html, duration_text, find_entry, format_minutes, load_durations,
    )
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from visit_durations import (
        DEFAULT_DURATIONS, duration_html, duration_text, find_entry, format_minutes, load_durations,
    )

ROOT = pref.ROOT
DEFAULT_OUTPUT = ROOT / "dist" / "municipalities"
JST = pref.JST
# 隣の地点までの直線距離がこれを超える区間があるときは、Google マップのルートを出さない。
# 島どうし（船で渡る区間）のように、道路のルートが意味を持たない場合があるため。
ROUTE_LINK_MAX_LEG_KM = 15.0
# ランキングの行と /trip/ のカードに並べる蓋の小さい画像の数。これより多いときは「+n」にまとめる
THUMB_LIMIT = 6
IMAGE_DIR = ROOT / "dataset" / "manhole" / "image"
# Google マップの経路 URL は、モバイルブラウザで開くと経由地が3か所まで（それ以外は9か所）。
# どの端末でも全地点を通れるよう、1本のリンクは出発地＋経由地3＋目的地の5地点までにして、
# それより多いときは前の区間の終点を次の区間の始点にして分ける。
ROUTE_LINK_MAX_STOPS = 5

_escape_attr = escape_attr
_json_for_script = json_for_script


def _short_prefecture_name(prefecture: str) -> str:
    """「都内」「府内」「県内」「道内」の頭。"""
    if prefecture == "北海道":
        return "道内"
    return prefecture[-1] + "内"


def _to_municipality_events(html: str) -> str:
    """都道府県ページの部品が埋める data-track を市区町村ページのイベント名に変える。

    部品（カード・写真・ポケモン）は `prefecture_*` のイベント名を直書きしている。
    同じ名前のまま送ると、県ページの成果（写真投稿の開始など）に市区町村ページの分が混ざる。
    """
    return html.replace('data-track="prefecture_', 'data-track="municipality_').replace(
        'data-legacy-track="prefecture_', 'data-legacy-track="municipality_'
    )


def _visitable(records: list[dict]) -> list[dict]:
    return [
        record for record in records
        if record.get("installed") is not False
        and isinstance(record.get("lat"), (int, float))
        and isinstance(record.get("lng"), (int, float))
    ]


def shortest_route(records: list[dict]) -> list[dict]:
    """全地点を1回ずつ通る、直線距離の合計が最短の順番（出発地と終着地は自由）。

    対象は1自治体の数地点（多くて十数）なので、地点数が少なければ全順列、
    多ければ各地点から近い順にたどった中で最短のものを使う。
    """
    points = _visitable(records)
    if len(points) <= 2:
        return points

    def leg(a: dict, b: dict) -> float:
        return distance_km(a["lat"], a["lng"], b["lat"], b["lng"])

    def total(order: list[dict]) -> float:
        return sum(leg(a, b) for a, b in zip(order, order[1:]))

    def tie_break(order: list[dict]) -> tuple[float, list[str]]:
        # 同じ長さの順路が複数あるとき（往路と復路）に、生成のたびに変わらないようにする
        return (round(total(order), 6), [str(r.get("id", "")) for r in order])

    if len(points) <= 8:
        return list(min(itertools.permutations(points), key=lambda o: tie_break(list(o))))

    candidates = []
    for start in points:
        order = [start]
        rest = [p for p in points if p is not start]
        while rest:
            nearest = min(rest, key=lambda p: (leg(order[-1], p), str(p.get("id", ""))))
            order.append(nearest)
            rest.remove(nearest)
        candidates.append(order)
    return min(candidates, key=tie_break)


def _route_segments(route: list[dict]) -> list[tuple[int, int]]:
    """リンクごとの (最初の地点, 最後の地点) の番号（0始まり・両端を含む）。隣の区間と端を共有する。"""
    if len(route) < 2:
        return []
    step = ROUTE_LINK_MAX_STOPS - 1
    return [
        (start, min(start + step, len(route) - 1))
        for start in range(0, len(route) - 1, step)
    ]


def _google_route_url(route: list[dict]) -> str:
    if len(route) < 2 or len(route) > ROUTE_LINK_MAX_STOPS:
        return ""
    coords = [f'{r["lat"]},{r["lng"]}' for r in route]
    url = (
        "https://www.google.com/maps/dir/?api=1"
        f"&origin={quote(coords[0])}&destination={quote(coords[-1])}"
    )
    if len(coords) > 2:
        url += "&waypoints=" + quote("|".join(coords[1:-1]))
    return url


def _stop_name(record: dict, municipality_name: str) -> str:
    # 「京都市 円山公園」→「円山公園」。市区町村ページの中では自治体名が重複する。
    # 施設名の無い蓋（「町田市（ゼニガメ）」）は自治体名しか手がかりが無いので残す。
    name = guide_stop_name(record)
    short = name.removeprefix(f"{municipality_name} ")
    return short if short != name else name


def _leg_label(km: float) -> str:
    # 同じ施設の中や隣どうしの蓋（町田の原町田6丁目など）は 0.0km と出てしまうので言い換える
    if km < 0.1:
        return "次はすぐ近く（直線100m未満）"
    if km < 1:
        return f"次まで直線約{round(km * 1000, -1):.0f}m"
    return f"次まで直線約{km:.1f}km"


def _trip_path(municipality: Municipality, durations: dict | None) -> str:
    """この市区町村の蓋がそっくり1つの /trip/ ページになっているとき、そのパス。無ければ ""。
    市ページと旅ページで同じ順路・同じ蓋カードが並ぶ重複を避けるのに使う（町田は6枚とも芹ヶ谷公園）。"""
    ids = ",".join(sorted(str(r.get("id", "")) for r in _visitable(municipality.records)))
    return (durations or {}).get("trip_paths", {}).get(ids, "") if ids else ""


def _trip_card(municipality: Municipality, trip_path: str, durations: dict | None) -> str:
    """順路の代わりに置く、旅ページへの案内。順番・時間・行き方は旅ページが持つ。"""
    name = municipality.name
    time = duration_text(municipality.records, durations or {})
    return (
        '<section id="route" class="visit-guide" aria-labelledby="route-heading">'
        f'<h2 id="route-heading">{escape(name)}のポケふたの回り方</h2>'
        f'<p>{escape(name)}の{municipality.count}枚は近くにまとまっています。'
        '回る順番・かかる時間の目安・行き方は、ポケふた旅のページにまとめました。'
        '場所の一覧と地図は、このまま下に続きます。</p>'
        + (f'<p class="visit-duration">{escape(time)}</p>' if time else "")
        + '<div class="municipality-actions">'
        f'<a class="button primary" href="{_escape_attr(trip_path)}" data-track="municipality_trip_click" '
        'data-surface="route" data-destination="trip">回り方・所要時間を見る</a></div>'
        '</section>'
    )


def _route_section(municipality: Municipality, durations: dict | None = None) -> str:
    route = shortest_route(municipality.records)
    if len(route) < 2:
        return ""
    trip_path = _trip_path(municipality, durations)
    if trip_path:
        return _trip_card(municipality, trip_path, durations)
    legs = [
        distance_km(a["lat"], a["lng"], b["lat"], b["lng"])
        for a, b in zip(route, route[1:])
    ]
    total_km = sum(legs)
    longest = max(legs)
    items = []
    for index, record in enumerate(route):
        mid = str(record.get("id", ""))
        leg_html = (
            f'<span class="route-leg">{_leg_label(legs[index])}</span>'
            if index < len(legs) else ""
        )
        items.append(
            f'<li><a href="#manhole-{_escape_attr(mid)}" data-track="municipality_route_stop_click" '
            f'data-surface="route" data-destination="manhole_list" data-position="{index + 1}" '
            f'data-content-id="{_escape_attr(mid)}">{escape(_stop_name(record, municipality.name))}</a>'
            f'<span>{escape(str(record.get("address") or ""))}</span>{leg_html}</li>'
        )
    name = municipality.name
    lead = (
        f"{name}の{len(route)}地点を、直線距離の合計がいちばん短くなる順に並べました。"
        + (
            f"この順にたどっても直線で合計約{round(total_km * 1000, -1):.0f}mと、近くにまとまっています。"
            if total_km < 1 else f"この順にたどると、直線で合計約{total_km:.1f}kmです。"
        )
    )
    if longest > ROUTE_LINK_MAX_LEG_KM:
        far_index = legs.index(longest)
        lead += (
            f"{_stop_name(route[far_index], name)}と{_stop_name(route[far_index + 1], name)}の間は"
            f"直線で約{longest:.0f}km離れているので、1日で回れるとは限りません。"
        )
    segments = _route_segments(route) if longest <= ROUTE_LINK_MAX_LEG_KM else []
    route_link = ""
    for position, (first, last) in enumerate(segments, start=1):
        label = (
            "この順番で経路案内" if len(segments) == 1
            else f"{first + 1}〜{last + 1}番目を経路案内"
        )
        route_link += (
            f'<a class="inline-link" href="{_escape_attr(_google_route_url(route[first:last + 1]))}" '
            'target="_blank" rel="noopener noreferrer" data-track="municipality_route_open" '
            f'data-surface="route" data-destination="google_maps_route" data-position="{position}">'
            f'{label}</a>'
        )
    return (
        '<section id="route" class="visit-guide" aria-labelledby="route-heading">'
        f'<h2 id="route-heading">{escape(name)}のポケふたを巡る順番</h2>'
        f'<p>{escape(lead)}</p>'
        f'<ol class="route-stops">{"".join(items)}</ol>'
        f'{duration_html(municipality.records, durations or {})}'
        '<div class="municipality-actions">'
        f'{route_link}'
        '<a class="inline-link" href="#prefecture-map" data-track="municipality_map_click" '
        'data-surface="route" data-destination="municipality_map">地図で見る</a></div>'
        '<p class="route-note">直線距離で結んだ目安です。実際の道のり・所要時間・交通手段は'
        '地図アプリや公式情報で確認してください。</p>'
        '</section>'
    )


def stop_thumbs_html(route: list[dict], total: int, image_dir: Path = IMAGE_DIR) -> str:
    """蓋の丸い小さい画像を回る順に並べる。画像の無い蓋は飛ばし、多いときは「+n」。"""
    # 行・カードのリンク名を短く保つため、画像は飾り（alt=""）にする（県ページのタイルと同じ）
    urls = [u for u in (pref.tile_image_url(str(r["id"]), image_dir) for r in route) if u]
    if not urls:
        return ""
    shown = urls[:THUMB_LIMIT]
    rest = total - len(shown)
    imgs = "".join(
        pref.card_image(u, size=32, sizes="40px")
        for u in shown
    )
    more = f'<span class="stop-thumb-more">+{rest}</span>' if rest > 0 else ""
    return f'<span class="stop-thumbs">{imgs}{more}</span>'


def _rank_label(municipality: Municipality) -> str:
    label = f"全国{municipality.national_rank}位"
    if municipality.national_tied > 1:
        label += f"（{municipality.national_tied}自治体が同数）"
    return label


def _hero_intro(municipality: Municipality) -> str:
    m = municipality
    return (
        f"{m.prefecture}{m.name}には{m.count}枚のポケふたがあります。"
        f"{_short_prefecture_name(m.prefecture)}{m.prefecture_total}枚のうち{m.count}枚がここに集まり、"
        f"市区町村別では{_rank_label(m)}の設置数です。"
    )


def _pokemon_summary(records: list[dict]) -> list[str]:
    return list(dict.fromkeys(
        name for record in records for name in clean_pokemons(record)
    ))


def _hero_photo(records: list[dict]) -> tuple[str, str]:
    """ヒーローに出す代表写真1枚（検索結果の写真つき表示・og:image 向け）。(og用URL, HTML) を返す。
    一覧と同じ並び（city, id 順）で最初に写真がある設置済みのふた。"""
    for record in sorted(
        (r for r in records if r.get("installed") is not False),
        key=lambda item: (item.get("city", ""), str(item.get("id", ""))),
    ):
        mid = str(record.get("id", "")).strip()
        url = pref.tile_image_url(mid, pref.ROOT / "dataset" / "manhole" / "image")
        if not url:
            continue
        name = manhole_name(record)
        html = (
            '<div class="hero-photos" data-count="1">'
            f'<a href="/manholes/{quote(mid)}/" data-track="municipality_manhole_click" '
            f'data-position="1" data-destination="{_escape_attr(mid)}" '
            f'data-content-id="{_escape_attr(mid)}" data-surface="hero_photos">'
            f'<img {pref.responsive_attrs(url, "(min-width: 960px) 240px, 120px")} '
            f'alt="{_escape_attr(name)}のポケふた" decoding="async" fetchpriority="high" '
            'width="360" height="360"></a></div>'
        )
        # og:image は検索結果・SNSの大きい表示に出るので、720px の _latest があればそれを使う
        og_url = url.replace("_lid.jpeg", "_latest.jpeg")
        if not (pref.ROOT / "dataset" / "manhole" / "image" / og_url.rsplit("/", 1)[-1]).exists():
            og_url = url
        return f"{BASE_URL}{og_url}", html
    return "", ""


def _seo(municipality: Municipality, has_trip: bool = False) -> tuple[str, str, str]:
    """has_trip: 旅ページが回り方を持っているとき、こちらは「場所・地図・ポケモン」に絞る（検索意図を分ける）。"""
    m = municipality
    pokemons = _pokemon_summary(m.records)
    pokemon_text = (
        "・".join(pokemons[:3]) + ("など" if len(pokemons) > 3 else "") + "の"
        if pokemons else ""
    )
    title = f"{m.name}のポケふた{m.count}枚はどこ？場所一覧・地図・" + ("会えるポケモン" if has_trip else "巡る順番")
    description = (
        f"{m.prefecture}{m.name}にあるポケふた{m.count}枚を一覧と地図で紹介。"
        f"{pokemon_text}設置場所と住所、現地写真、"
        + ("会えるポケモンを確認できます。回り方と所要時間はポケふた旅のページへ。" if has_trip
           else "近い順に巡る順番を確認できます。")
    )
    h1 = f"{m.name}（{m.prefecture}）のポケふた{m.count}枚"
    return title, description, h1


def _related_html(municipality: Municipality, others: list[Municipality]) -> str:
    m = municipality
    pref_slug = m.prefecture_slug
    same_pref = [o for o in others if o.prefecture == m.prefecture and o.path and o is not m]
    links = "".join(
        f'<a href="{_escape_attr(o.path)}" data-track="municipality_related_click" '
        f'data-surface="related" data-destination="{_escape_attr(o.slug)}">'
        f'{escape(o.name)} {o.count}枚</a>'
        for o in same_pref
    )
    same_pref_html = (
        f'<p class="related-label">{escape(m.prefecture)}のほかの市区町村</p>'
        f'<div class="related-links">{links}</div>'
        if links else ""
    )
    return (
        '<section aria-labelledby="related-heading">'
        f'<h2 id="related-heading">{escape(m.prefecture)}・全国から探す</h2>'
        f'{same_pref_html}'
        '<div class="municipality-actions">'
        f'<a class="inline-link" href="/prefectures/{quote(pref_slug)}/" '
        'data-track="municipality_prefecture_click" data-surface="related" '
        f'data-destination="{_escape_attr(pref_slug)}">{escape(m.prefecture)}のポケふた'
        f'{m.prefecture_total}枚を見る</a>'
        '<a class="inline-link" href="/municipalities/" data-track="municipality_ranking_click" '
        'data-surface="related" data-destination="ranking">ポケふたが多い市区町村ランキング</a>'
        '</div></section>'
    )


EXTRA_CSS = """
    .route-stops { margin: 12px 0 0; padding-left: 1.6em; display: grid; gap: 8px; }
    .route-stops li { padding: 8px 10px; border-radius: 12px; background: #fffaf0; }
    .route-stops li a { font-weight: 850; }
    .route-stops li span { display: block; color: #62564a; font-size: .82rem; }
    .route-stops li .route-leg { color: #6b4aa2; font-weight: 800; }
    .route-note { margin: 10px 0 0; color: #75685c; font-size: .78rem; }
    .ranking-table { width: 100%; border-collapse: collapse; font-size: .92rem; }
    .ranking-table th, .ranking-table td { padding: 8px 6px; border-bottom: 1px solid #ece4d7; text-align: left; }
    .ranking-table th { color: #75685c; font-size: .78rem; }
    .ranking-table td.num { text-align: right; font-weight: 850; white-space: nowrap; }
    .ranking-table td small { display: block; color: #75685c; font-size: .75rem; }
    .ranking-table td small.ranking-time { color: #6b4aa2; }
    /* 市区町村の列に蓋の画像が並ぶと、狭い画面で都道府県名が1文字ずつ折り返すので止める */
    .ranking-table td:nth-child(3) { white-space: nowrap; }
    .related-links small { margin-left: 6px; color: #6b4aa2; font-size: .75rem; }
    .trip-hero {
      position: relative; overflow: hidden; margin-top: 18px; padding: 24px 28px;
      border: 1px solid rgba(20,84,79,.18); border-radius: 24px;
      background: linear-gradient(135deg, #f1faf6, #fffaf0);
      box-shadow: 0 14px 32px rgba(77,56,30,.08);
    }
    .trip-hero::after {
      content: ""; position: absolute; width: 200px; height: 200px; right: -60px; top: -80px;
      border: 36px solid rgba(20,84,79,.08); border-radius: 50%;
    }
    .trip-hero .hero-kicker { color: #14544f; }
    .trip-hero h2 { margin: 4px 0 8px; font-size: clamp(1.4rem, 4.5vw, 2.1rem); line-height: 1.2; }
    .trip-hero-lead { max-width: 720px; margin: 0 0 14px; color: #574b41; font-weight: 650; }
    .trip-hero .related-links a { background: rgba(255,255,255,.8); }
    @media (max-width: 700px) {
      .trip-hero { padding: 20px 18px; }
      /* スマホではチップを上位4つだけ（全部並べるとカードが画面1枚分になる）。残りはボタンから */
      .trip-hero .related-links a:nth-child(n+5) { display: none; }
    }
    .hero-picks {
      position: relative; z-index: 1; display: grid; gap: 10px;
      grid-template-columns: repeat(auto-fill, minmax(min(100%, 220px), 1fr));
    }
    .hero-pick {
      display: grid; align-content: start; gap: 2px; padding: var(--zukan-card-space, 12px);
    }
    .hero-pick > span:first-child { color: #75685c; font-size: .75rem; font-weight: 800; }
    .hero-pick b { font-size: var(--zukan-card-title-size, 1rem); }
    .hero-pick strong { color: #6b4aa2; }
    .hero-pick small { color: #62564a; font-size: .78rem; }
    .hero-pick .stop-thumbs img { width: 40px; height: 40px; }
    /* 代表写真は1枚だけ。県ページ用の4枚並び（72px）や右列いっぱいの円にならないよう大きさを決める */
    .hero-side .hero-photos[data-count="1"] { justify-items: center; }
    .hero-side .hero-photos[data-count="1"] a { width: min(100%, 220px); }
    @media (max-width: 700px) {
      .hero-side .hero-photos[data-count="1"] { grid-template-columns: minmax(0, 1fr); margin-bottom: 14px; }
      .hero-side .hero-photos[data-count="1"] a { width: 120px; }
    }
    .stop-thumbs { display: flex; flex-wrap: wrap; align-items: center; gap: 3px; margin: 4px 0 2px; }
    .stop-thumbs img { width: 32px; height: 32px; border-radius: 50%; }
    .stop-thumb-more { color: #75685c; font-size: .75rem; font-weight: 800; }
"""


def _head(
    title: str, description: str, canonical: str, json_ld: dict, with_map: bool,
    site_suffix: bool = False, og_image: str = "", extra_css: str = "",
) -> str:
    # 旅・特集もこの関数を使う。<title> のサイト名は市区町村ページだけで付ける
    head_title = f"{title}｜ポケふた図鑑" if site_suffix else title
    og_image = og_image or OG_IMAGE
    leaflet_css = (
        '  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"\n'
        '    integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="">\n'
        if with_map else ""
    )
    return f"""<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(head_title)}</title>
  <meta name="description" content="{_escape_attr(description)}">
  <meta name="robots" content="index,follow,max-image-preview:large">
  <meta property="og:type" content="website">
  <meta property="og:locale" content="ja_JP">
  {og_site_name("ja_JP")}
  <meta property="og:title" content="{_escape_attr(title)}">
  <meta property="og:description" content="{_escape_attr(description)}">
  <meta property="og:url" content="{_escape_attr(canonical)}">
  <meta property="og:image" content="{_escape_attr(og_image)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{_escape_attr(title)}">
  <meta name="twitter:description" content="{_escape_attr(description)}">
  <meta name="twitter:image" content="{_escape_attr(og_image)}">
  <link rel="canonical" href="{_escape_attr(canonical)}">
  <link rel="icon" href="/assets/pokefuta-marker.svg" type="image/svg+xml">
{leaflet_css}  <script type="application/ld+json">{_json_for_script(json_ld)}</script>
  <style>
{pref.PAGE_CSS}{EXTRA_CSS}{extra_css}{rakuten.CSS}{rakuten.EXPERIENCE_CSS}{pref.CARD_CSS}  </style>
</head>
"""


def _analytics_script(page_path: str, page_type: str, prefecture_slug: str, municipality_slug: str) -> str:
    context = {
        "page_path": page_path,
        "site_type": "map",
        "page_type": page_type,
    }
    if prefecture_slug:
        context["prefecture"] = prefecture_slug
    defaults = {"event_category": "municipality_growth", "surface": f"{page_type}_page"}
    if municipality_slug:
        defaults["municipality"] = municipality_slug
    return f"""  <script src="/assets/analytics.js?v=20261018a"></script>
  <script>
    window.PokefutaAnalytics.init({_json_for_script(context)});
    const municipalityEventDefaults = {_json_for_script(defaults)};
    function trackMunicipalityEvent(name, params) {{
      window.PokefutaAnalytics.trackEvent(name, Object.assign({{}}, municipalityEventDefaults, params || {{}}));
    }}
    window.PokefutaAnalytics.bindClickTracking(municipalityEventDefaults, {{ detail: true }});
  </script>
"""


def build_page(
    municipality: Municipality,
    all_municipalities: list[Municipality],
    pokemon_slugs: dict[str, str],
    photos: dict[str, dict],
    durations: dict | None = None,
) -> str:
    m = municipality
    pref_slug = m.prefecture_slug
    canonical = f"{BASE_URL}{m.path}"
    trip_path = _trip_path(m, durations)
    title, description, h1 = _seo(m, bool(trip_path))
    records = m.records
    pokemons = _pokemon_summary(records)

    map_points = [
        {
            "id": str(record.get("id", "")),
            "lat": record.get("lat"),
            "lng": record.get("lng"),
            "name": manhole_name(record),
            "pokemons": clean_pokemons(record),
            "is_preinstall": record.get("installed") is False,
            "photo_url": (
                pref._photo_asset_url(record, photos.get(str(record.get("id", "")), {}))
                if record.get("installed") is not False
                and str(record.get("id", "")) in photos
                else ""
            ),
        }
        for record in records
        if isinstance(record.get("lat"), (int, float))
        and isinstance(record.get("lng"), (int, float))
    ]

    hero_photo_url, hero_photo_html = _hero_photo(records)
    manhole_html = _to_municipality_events(pref._manhole_cards(records, photos, pref_slug))
    pokemon_html = _to_municipality_events(pref._pokemon_cards(records, pokemon_slugs))
    route_html = _route_section(m, durations)
    related_html = _related_html(m, all_municipalities)
    hero_summary = (
        f"{'・'.join(pokemons[:6])}{'など' if len(pokemons) > 6 else ''}、"
        f"{len(pokemons)}種類のポケモンに会えます。"
        if pokemons else f"{m.name}のポケふた{m.count}枚の場所をまとめています。"
    )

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
                {"@type": "ListItem", "position": 3, "name": m.prefecture,
                 "item": f"{BASE_URL}/prefectures/{pref_slug}/"},
                {"@type": "ListItem", "position": 4, "name": m.name, "item": canonical},
            ],
        },
        "mainEntity": {
            "@type": "ItemList",
            "numberOfItems": m.count,
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": index,
                    "name": f"{manhole_name(record)}のポケふた",
                    "url": f"{BASE_URL}/manholes/{quote(str(record.get('id', '')))}/",
                }
                for index, record in enumerate(
                    sorted(records, key=lambda r: (r.get("city", ""), str(r.get("id", "")))), start=1
                )
            ],
        },
    }

    if trip_path:
        route_button = (
            f'<a class="button secondary" href="{_escape_attr(trip_path)}" data-track="municipality_trip_click" '
            'data-surface="hero" data-destination="trip">回り方・所要時間</a>'
        )
    else:
        route_button = (
            '<a class="button secondary" href="#route" data-track="municipality_route_click" '
            'data-surface="hero" data-destination="route">巡る順番を見る</a>'
            if route_html else ""
        )
    affiliate_html = rakuten.block_html(
        f"{m.name}のポケふためぐりに", event="municipality_affiliate_click", surface="municipality",
        prefecture=m.prefecture, pref_slug=pref_slug,
        page=f"ja/municipalities/{pref_slug}/{m.slug}",
        experience=rakuten.experience_for(r["id"] for r in m.records if r.get("installed") is not False),
        hotel_area=rakuten.MUNICIPALITY_HOTEL_AREAS.get(f"{pref_slug}/{m.slug}", ""), place=m.name,
        car=f"{pref_slug}/{m.slug}" not in rakuten.NO_CAR_MUNICIPALITIES,
    )
    return _head(title, description, canonical, json_ld, with_map=True, site_suffix=True, og_image=hero_photo_url) + f"""<body>
  <main class="page">
    <nav class="breadcrumb" aria-label="パンくず">
      <a href="/">ポケふた図鑑</a><span>›</span>
      <a href="/prefectures/">都道府県一覧</a><span>›</span>
      <a href="/prefectures/{quote(pref_slug)}/">{escape(m.prefecture)}</a><span>›</span>
      <span>{escape(m.name)}</span>
    </nav>
    <header class="hero prefecture-hero">
      <div class="hero-heading">
        <p class="hero-kicker">市区町村別 ポケふたガイド</p>
        <h1>{escape(h1)}</h1>
      </div>
      <div class="hero-main">
        <p>{escape(_hero_intro(m))}</p>
        <div class="stats stats-3" aria-label="{_escape_attr(m.name)}の集計">
          <div class="stat"><span>設置枚数</span><strong>{m.count}枚</strong></div>
          <div class="stat"><span>市区町村別</span><strong>全国{m.national_rank}位</strong>{
            f'<small>{m.national_tied}自治体が同数</small>' if m.national_tied > 1 else ''}</div>
          <div class="stat"><span>{escape(m.prefecture)}内</span><strong>{m.count}/{m.prefecture_total}枚</strong></div>
        </div>
        <div class="hero-actions">
          <a class="button primary" href="#manhole-list" data-track="municipality_list_click"
            data-surface="hero" data-destination="manhole_list">場所一覧を見る</a>
          {route_button}
          <a class="button tertiary" href="#prefecture-map" data-track="municipality_map_click"
            data-surface="hero" data-destination="municipality_map">地図で探す</a>
        </div>
      </div>
      <div class="hero-side">
        {hero_photo_html}
        <div class="hero-summary" aria-label="{_escape_attr(m.name)}のサマリー">
          <span>会えるポケモン</span>
          <p>{escape(hero_summary)}</p>
        </div>
      </div>
    </header>

    {route_html}

    {affiliate_html}

    <section aria-labelledby="map-heading">
      <div class="section-heading-row">
        <h2 id="map-heading">{escape(m.name)}のポケふたマップ</h2>
        <p>ピンから詳細・行き方へ。設置済みのポケふたは写真投稿にも進めます。</p>
      </div>
      <div class="map-toolbar">
        {pref.map_legend_html(map_points)}
      </div>
      <div id="prefecture-map"></div>
      <p class="map-note">地図はドラッグとピンチ操作に対応。スクロール中の誤操作を防ぐため、マウスホイール拡大は無効です。</p>
    </section>

    <section id="manhole-list" aria-labelledby="manhole-heading">
      <div class="section-heading-row">
        <h2 id="manhole-heading">{escape(m.name)}のポケふた一覧</h2>
        <p>写真から詳細へ。訪れたポケふたは写真で記録できます。</p>
      </div>
      <div class="manhole-grid">{manhole_html}</div>
    </section>

    <section aria-labelledby="pokemon-heading">
      <h2 id="pokemon-heading">{escape(m.name)}で会えるポケモン</h2>
      <div class="pokemon-grid">{pokemon_html}</div>
    </section>

    {related_html}
    <footer><a href="/prefectures/{quote(pref_slug)}/">{escape(m.prefecture)}のポケふたへ戻る</a></footer>
  </main>
{_analytics_script(m.path, "municipality", pref_slug, m.slug or "")}  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
    integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
{pref._map_script(map_points, campaign_params(pref_slug), "municipality", "trackMunicipalityEvent")}
</body>
</html>
"""


# 「ポケふたがある市町村が多い都道府県」に並べる数
COVERAGE_TABLE_LIMIT = 10

# ランキングページだけの見た目。検索から来た人が「どこが一番多いか」を1画面目で読めるよう、
# ヒーローに答えの1文と集計を置き、ランキングは枚数ごとのまとまり（9枚・6枚・5枚…）にカードで並べる。
# PC は3列、スマホは1列。カードの中は 順位｜名前・県｜枚数 の1行、その下に蓋の画像と補足
RANKING_CSS = """
    .rank-hero { grid-template-columns: minmax(0, 1fr) 340px; align-items: stretch; }
    /* 「ラ／ンキング」のように語の途中で折り返さないよう、<wbr> の所でだけ折り返す */
    .rank-hero h1 { font-size: clamp(1.65rem, 4vw, 2.6rem); word-break: keep-all; }
    .rank-hero .hero-main { position: relative; z-index: 1; align-self: center; }
    .rank-answer { max-width: 680px; margin: 0; color: #3a3128; font-size: 1.02rem; font-weight: 650; line-height: 1.75; }
    .rank-answer strong { color: #b5483c; }
    .rank-stats {
      position: relative; z-index: 1; display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin: 0;
    }
    .rank-stats div {
      display: grid; align-content: center; padding: 12px 14px; border-radius: 15px;
      background: rgba(255,255,255,.74); box-shadow: inset 0 0 0 1px rgba(93,67,35,.11);
    }
    .rank-stats dt { color: #75685c; font-size: .74rem; font-weight: 850; white-space: nowrap; }
    .rank-stats dd { margin: 0; color: #57408f; font-size: 1.6rem; font-weight: 900; line-height: 1.25; }
    .rank-stats dd small { margin-left: 2px; font-size: .8rem; }
    .rank-grid {
      display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr));
      gap: 10px; margin: 0; padding: 0; list-style: none;
    }
    .rank-grid > li { display: grid; min-width: 0; }
    .rank-card {
      display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center;
      align-content: start; gap: 4px 10px; padding: 12px 14px;
    }
    .rank-badge {
      display: grid; place-items: center; min-width: 42px; height: 42px; padding: 0 4px;
      border-radius: 12px; background: #f0e9fb; color: #57408f; font-size: .9rem; font-weight: 900;
    }
    .rank-card[data-rank="1"] .rank-badge { background: #f6d77a; color: #5b4300; }
    .rank-card[data-rank="2"] .rank-badge { background: #dfe3e8; color: #3d4652; }
    .rank-card[data-rank="3"] .rank-badge { background: #ecc39c; color: #5a3517; }
    .rank-name { min-width: 0; }
    .rank-name b { display: block; overflow: hidden; color: #176f68; font-size: 1.08rem; text-overflow: ellipsis; white-space: nowrap; }
    .rank-name small { color: #75685c; font-size: .78rem; font-weight: 800; }
    .rank-count { color: #332f2a; font-size: 1.5rem; font-weight: 900; line-height: 1; white-space: nowrap; }
    .rank-count small { margin-left: 1px; font-size: .78rem; }
    .rank-card .stop-thumbs, .rank-meta { grid-column: 1 / -1; }
    .rank-card .stop-thumbs { margin: 4px 0 0; }
    .rank-card .stop-thumbs img { width: 34px; height: 34px; }
    .rank-meta { display: flex; flex-wrap: wrap; gap: 4px 8px; }
    .rank-meta:empty { display: none; }
    .rank-meta span { color: #62564a; font-size: .76rem; font-weight: 750; }
    .rank-meta .rank-time { color: #6b4aa2; }
    .rank-meta .rank-tag { padding: 1px 8px; border-radius: 999px; background: #f3efe7; }
    .rank-singles { margin: 16px 0 0; color: #62564a; font-size: .88rem; }
    .trip-band .related-links { margin-bottom: 12px; }
    .faq h3 { margin: 16px 0 4px; font-size: 1rem; }
    .faq h3:first-of-type { margin-top: 0; }
    .faq p { margin: 0; color: #3a3128; }
    .coverage-bar {
      display: inline-block; width: 80px; height: 8px; margin-left: 8px; overflow: hidden;
      border-radius: 999px; background: #ece4d7; vertical-align: middle;
    }
    .coverage-bar i { display: block; height: 100%; background: #6b4aa2; }
    @media (max-width: 700px) {
      .rank-hero { display: block; }
      .rank-stats { margin-top: 16px; grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .rank-stats div { padding: 8px 12px; }
      .rank-stats dt { white-space: normal; }
      .rank-stats dd { font-size: 1.25rem; }
      /* スマホはヒーローのすぐ下がランキングなので、ボタンは出さずに1画面目に1位のカードを入れる */
      .rank-hero .hero-actions { display: none; }
      .coverage-bar { display: none; }
    }
"""


def _coverage_sections(coverage: dict[str, PrefectureCoverage] | None) -> str:
    """都道府県単位のカバー率。全市町村にある県と、ポケふたがある市町村が多い県。"""
    if not coverage:
        return ""

    def pref_link(pref_name: str, surface: str) -> str:
        slug = pref.PREFECTURE_SLUGS[pref_name]
        return (
            f'<a href="/prefectures/{quote(slug)}/" data-track="municipality_prefecture_click" '
            f'data-surface="{surface}" data-destination="{_escape_attr(slug)}">{escape(pref_name)}</a>'
        )

    complete = complete_prefectures(coverage)
    complete_html = ""
    if complete:
        items = "".join(
            f"<li>{pref_link(pref, 'coverage_complete')}"
            f"<span>{coverage[pref].total}市町村・{sum(coverage[pref].counts.values())}枚</span></li>"
            for pref in complete
        )
        complete_html = (
            '<section class="municipality-guide" aria-labelledby="complete-heading">'
            f'<h2 id="complete-heading">全市町村にポケふたがある{len(complete)}県</h2>'
            "<p>県内のすべての市町村に1枚以上のポケふたがある都道府県です。"
            "1つの県を回り切ると、その県の全市町村を訪れたことになります。</p>"
            f"<ul>{items}</ul></section>"
        )
    ranked = sorted(
        (c for c in coverage.values() if c.covered),
        key=lambda c: (-c.covered, -c.percent, c.prefecture),
    )[:COVERAGE_TABLE_LIMIT]
    rows = "".join(
        "<tr>"
        f'<td class="num">{c.covered_rank}位</td>'
        f"<td>{pref_link(c.prefecture, 'coverage_table')}"
        f"{'<small>全市町村に設置</small>' if c.is_complete else ''}</td>"
        f'<td class="num">{c.covered}<small>/{c.total}市町村中</small></td>'
        f'<td class="num">{c.percent}%'
        f'<span class="coverage-bar" aria-hidden="true"><i style="width:{min(c.percent, 100)}%"></i></span></td>'
        "</tr>"
        for c in ranked
    )
    return (
        complete_html
        + '<section aria-labelledby="coverage-rank-heading">'
        '<div class="section-heading-row">'
        '<h2 id="coverage-rank-heading">ポケふたがある市町村が多い都道府県</h2>'
        "<p>県内の何市町村にポケふたがあるか。枚数ではなく、設置されている市町村の数で並べています。</p>"
        "</div>"
        '<table class="ranking-table">'
        "<thead><tr><th>順位</th><th>都道府県</th><th>ポケふたがある市町村</th><th>県内の割合</th></tr></thead>"
        f"<tbody>{rows}</tbody></table>"
        '<p class="route-note">市町村数は総務省の公表値（東京都は特別区を含む）。政令市は1市として数えています。</p>'
        "</section>"
    )


def _ranking_target(m: Municipality) -> tuple[str, str, str]:
    """カードの行き先・計測用の行き先・補足のタグ。ページの無い自治体は県ページへ送る。"""
    if m.path:
        return m.path, m.slug or "", ""
    tag = "県内のポケふたはここだけ" if m.covers_prefecture else ""
    return f"/prefectures/{quote(m.prefecture_slug)}/", m.prefecture_slug, tag


def _typical_minutes(m: Municipality, durations: dict | None) -> int | None:
    # 全部を1日で回った人の中央値（「平均的な人」）。外れ値に引っ張られる平均は使わない
    # 一部の地点の時間（measured_label、宇治の川沿いなど）は「全部」の時間ではないので出さない
    entry = find_entry(m.records, durations or {})
    if entry and entry.get("median_minutes") is not None and not entry.get("measured_label"):
        return entry["median_minutes"]
    return None


def _ranking_card(m: Municipality, durations: dict | None, image_dir: Path) -> str:
    target, destination, tag = _ranking_target(m)
    meta = ""
    if tag:
        meta += f'<span class="rank-tag">{escape(tag)}</span>'
    minutes = _typical_minutes(m, durations)
    if minutes is not None:
        meta += f'<span class="rank-time">全部回る目安 約{escape(format_minutes(minutes))}</span>'
    return (
        "<li>"
        + pref.card_open("rank-card", href=target, attrs={
            "data-track": "municipality_ranking_row_click", "data-surface": "ranking_table",
            "data-destination": destination, "data-rank": str(m.national_rank),
        })
        + f'<span class="rank-badge">{m.national_rank}位</span>'
        f'<span class="rank-name"><b>{escape(m.name)}</b><small>{escape(m.prefecture)}</small></span>'
        f'<span class="rank-count">{m.count}<small>枚</small></span>'
        f'{stop_thumbs_html(shortest_route(m.records), m.count, image_dir)}'
        f'<span class="rank-meta">{meta}</span>'
        "</a></li>"
    )


def _tiers(listed: list[Municipality]) -> list[tuple[int, list[Municipality]]]:
    """枚数ごとのまとまり。listed は多い順に並んでいる。"""
    return [(count, list(group)) for count, group in itertools.groupby(listed, key=lambda m: m.count)]


def _ranking_sections(listed: list[Municipality], durations: dict | None, image_dir: Path) -> str:
    # 枚数ごとに見出しで区切ると、上位の1自治体だけの段で PC の横幅が空くので、1つの並びにする。
    # 同じ枚数は同じ順位（バッジ）で分かる
    cards = "".join(_ranking_card(m, durations, image_dir) for m in listed)
    return f'<ol class="rank-grid">{cards}</ol>' if cards else ""


def _join_places(group: list[Municipality], limit: int = 2) -> str:
    names = [f"{m.prefecture}{m.name}" for m in group[:limit]]
    text = "・".join(names)
    if len(group) > limit:
        text += f"ほか{len(group) - limit}自治体"
    return text


def _ranking_answer(listed: list[Municipality]) -> tuple[str, str]:
    """ヒーローの答え（HTML）と、description・FAQ に使う同じ内容の文。"""
    tiers = _tiers(listed)
    if not tiers:
        return "", ""
    top_count, top_group = tiers[0]
    top = _join_places(top_group, limit=3)
    html = f"ポケふたがいちばん多い市区町村は<strong>{escape(top)}（{top_count}枚）</strong>です。"
    text = f"ポケふたがいちばん多い市区町村は{top}（{top_count}枚）です。"
    rest = []
    for count, group in tiers[1:3]:
        each = "各" if len(group) > 1 else ""
        rest.append(f"{group[0].national_rank}位は{_join_places(group)}（{each}{count}枚）")
    if rest:
        tail = "、".join(rest) + "と続きます。"
        html += escape(tail)
        text += tail
    return html, text


def _as_of_month(today: str) -> str:
    """「2026年12月20日」→「2026年12月」。形が違うときは空（タイトルに付けない）。"""
    match = re.match(r"(\d{4})年(\d{1,2})月", today)
    return f"{match.group(1)}年{match.group(2)}月" if match else ""


def _trip_section(trips: list[tuple[str, str, int, str]] | None) -> str:
    """ルート案内（/trip/）。ランキングを見たあと「まとめて回るなら」と進めるようにする。"""
    if not trips:
        return ""
    chips = "".join(
        f'<a href="{_escape_attr(path)}" data-track="municipality_trip_click" data-surface="trip_announce" '
        f'data-destination="trip">{escape(name)} {count}枚'
        f'{f"<small>{escape(time)}</small>" if time else ""}</a>'
        for name, path, count, time in trips
    )
    return (
        '<section class="trip-band" aria-labelledby="trip-announce-heading">'
        '<div class="section-heading-row">'
        '<h2 id="trip-announce-heading">まとめて回るならポケふた旅</h2>'
        "<p>ポケふたが近くに集まっているエリアを、回る順番・時間の目安・Googleマップの順路つきで案内しています。</p>"
        "</div>"
        f'<div class="related-links">{chips}</div>'
        '<a class="inline-link" href="/trip/" data-track="municipality_trip_click" data-surface="trip_announce" '
        'data-destination="trip_index">ポケふた旅の一覧を見る</a></section>'
    )


def _faq_section(
    listed: list[Municipality], answer: str, coverage: dict[str, PrefectureCoverage] | None,
) -> str:
    """検索でよく聞かれる問いに1文で答える。中身はランキングと同じデータから作る。"""
    items: list[tuple[str, str]] = []
    if answer:
        items.append(("ポケふたがいちばん多い市区町村はどこ？", answer))
    solo = [m for m in listed if m.covers_prefecture]
    if solo:
        names = "、".join(f"{m.prefecture}の{m.name}（{m.count}枚）" for m in solo)
        items.append((
            "県内のポケふたが1つの市町村に集まっているのは？",
            f"{names}です。その県のポケふたを全部見るなら、この市町村だけ回れば足ります。",
        ))
    complete = complete_prefectures(coverage) if coverage else []
    if complete:
        items.append((
            "県内のすべての市町村にポケふたがある県は？",
            f"{'・'.join(complete)}です（{len(complete)}県）。",
        ))
    if not items:
        return ""
    body = "".join(f"<h3>{escape(q)}</h3><p>{escape(a)}</p>" for q, a in items)
    return f'<section class="faq" aria-labelledby="faq-heading"><h2 id="faq-heading">よくある質問</h2>{body}</section>'


def build_ranking_page(
    municipalities: list[Municipality],
    total_manholes: int,
    today: str,
    coverage: dict[str, PrefectureCoverage] | None = None,
    trips: list[tuple[str, str, int, str]] | None = None,
    durations: dict | None = None,
    image_dir: Path = IMAGE_DIR,
) -> str:
    listed = [m for m in municipalities if m.count >= RANKING_MIN_MANHOLES]
    singles = sum(1 for m in municipalities if m.count < RANKING_MIN_MANHOLES)
    canonical = f"{BASE_URL}/municipalities/"
    month = _as_of_month(today)
    heading = "ポケふたが多い市区町村ランキング"
    title = f"{heading}【{month}】" if month else heading
    answer_html, answer_text = _ranking_answer(listed)
    description = (
        answer_text
        + f"全国{total_manholes}枚・{len(municipalities)}市区町村のうち、"
        f"{RANKING_MIN_MANHOLES}枚以上ある{len(listed)}自治体を枚数順に、設置場所と回る時間の目安つきで紹介します。"
    )
    any_time = any(_typical_minutes(m, durations) is not None for m in listed)
    time_note = (
        '<p class="route-note">「全部回る目安」は、その市区町村のポケふたを1日で全部訪れた'
        "写真館の利用者の所要時間の中央値です。</p>"
        if any_time else ""
    )
    item_list = {
        "@type": "ItemList",
        "name": heading,
        "numberOfItems": len(listed),
        "itemListOrder": "https://schema.org/ItemListOrderDescending",
        "itemListElement": [
            {
                "@type": "ListItem", "position": i,
                "name": f"{m.prefecture}{m.name}（{m.count}枚）",
                "url": BASE_URL + _ranking_target(m)[0],
            }
            for i, m in enumerate(listed, 1)
        ],
    }
    json_ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "description": description,
        "url": canonical,
        "isPartOf": {"@type": "WebSite", "name": "ポケふた図鑑", "url": BASE_URL},
        "mainEntity": item_list,
        "breadcrumb": {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "ポケふた図鑑", "item": f"{BASE_URL}/"},
                {"@type": "ListItem", "position": 2, "name": "全国一覧", "item": f"{BASE_URL}/summary/"},
                {"@type": "ListItem", "position": 3, "name": "市区町村ランキング", "item": canonical},
            ],
        },
    }
    kicker = f"{month}時点・市区町村別" if month else "市区町村別 ポケふたガイド"
    trip_button = (
        '<a class="button tertiary" href="/trip/" data-track="municipality_trip_click" '
        'data-surface="hero" data-destination="trip_index">まとめて回れるエリア</a>'
        if trips else ""
    )
    return _head(
        title, description, canonical, json_ld, with_map=False, site_suffix=True, extra_css=RANKING_CSS,
    ) + f"""<body>
  <main class="page">
    <nav class="breadcrumb" aria-label="パンくず">
      <a href="/">ポケふた図鑑</a><span>›</span>
      <a href="/summary/">全国一覧</a><span>›</span>
      <span>市区町村ランキング</span>
    </nav>
    <header class="hero rank-hero">
      <div class="hero-main">
        <p class="hero-kicker">{escape(kicker)}</p>
        <h1>ポケふたが多い<wbr>市区町村ランキング</h1>
        <p class="rank-answer">{answer_html}</p>
        <div class="hero-actions">
          <a class="button primary" href="#ranking-heading" data-track="municipality_ranking_jump"
            data-surface="hero" data-destination="ranking">ランキングを見る</a>
          {trip_button}
        </div>
      </div>
      <dl class="rank-stats" aria-label="全国の集計">
        <div><dt>全国のポケふた</dt><dd>{total_manholes}<small>枚</small></dd></div>
        <div><dt>ポケふたがある市区町村</dt><dd>{len(municipalities)}</dd></div>
        <div><dt>{RANKING_MIN_MANHOLES}枚以上ある市区町村</dt><dd>{len(listed)}</dd></div>
        <div><dt>1枚だけの市区町村</dt><dd>{singles}</dd></div>
      </dl>
    </header>

    <section aria-labelledby="ranking-heading">
      <div class="section-heading-row">
        <h2 id="ranking-heading">{RANKING_MIN_MANHOLES}枚以上ある{len(listed)}市区町村</h2>
        <p>枚数が同じ自治体は同じ順位です。カードから設置場所の一覧・地図・回る順番を見られます。</p>
      </div>
      {_ranking_sections(listed, durations, image_dir)}
      <p class="rank-singles">ほかの{singles}市区町村には1枚ずつあります。都道府県のページから探せます。</p>
      {time_note}
    </section>

    {_trip_section(trips)}

    {_faq_section(listed, answer_text, coverage)}

    {_coverage_sections(coverage)}

    <section aria-labelledby="pref-heading">
      <h2 id="pref-heading">都道府県から探す</h2>
      <div class="municipality-actions">
        <a class="inline-link" href="/prefectures/" data-track="municipality_prefecture_click"
          data-surface="related" data-destination="prefectures">都道府県別のポケふた一覧</a>
        <a class="inline-link" href="/summary/" data-track="municipality_summary_click"
          data-surface="related" data-destination="summary">全国のポケふた一覧</a>
      </div>
    </section>
    <footer><a href="/summary/">全国のポケふた一覧へ戻る</a></footer>
  </main>
{_analytics_script("/municipalities/", "municipality_ranking", "", "")}</body>
</html>
"""


def generate_all(
    records: list[dict],
    slugs: dict[str, str],
    pokemon_slugs: dict[str, str],
    photos: dict[str, dict],
    output_dir: Path,
    today: str | None = None,
    durations: dict | None = None,
    trips: list[tuple[str, str, int, str]] | None = None,
) -> list[Municipality]:
    municipalities = build_municipalities(records, slugs)
    pages = [m for m in municipalities if m.path]
    for m in pages:
        out_dir = output_dir / m.prefecture_slug / m.slug
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text(
            build_page(m, municipalities, pokemon_slugs, photos, durations), encoding="utf-8"
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    active_total = sum(m.count for m in municipalities)
    today = today or datetime.now(JST).strftime("%Y年%-m月%-d日")
    (output_dir / "index.html").write_text(
        build_ranking_page(
            municipalities, active_total, today, prefecture_coverage(records), trips, durations
        ),
        encoding="utf-8",
    )
    return pages


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manholes", type=Path, default=pref.DEFAULT_MANHOLES)
    parser.add_argument("--pokemon", type=Path, default=pref.DEFAULT_POKEMON)
    parser.add_argument("--photos", type=Path, default=pref.DEFAULT_PHOTOS)
    parser.add_argument("--durations", type=Path, default=DEFAULT_DURATIONS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    records = load_records(args.manholes)
    slugs = load_slugs()
    missing = missing_slugs(build_municipalities(records, slugs))
    if missing:
        # 新しく条件を満たした自治体。ページは作らないがデプロイは止めない（日次の自動更新で起きうる）。
        # dataset/municipality_slugs.json に足せば次のデプロイで出る。
        print(f"[generate_municipality_pages] WARNING: slug が無いので作らない: {', '.join(missing)}")
    durations = load_durations(args.durations)
    # generate_trip_pages はこのモジュールを import するので、ここで遅れて読む
    try:
        from apps.scraper.generate_trip_pages import trip_summaries
        from apps.scraper.visit_durations import load_trip_areas
    except ModuleNotFoundError as exc:
        if exc.name != "apps":
            raise
        from generate_trip_pages import trip_summaries
        from visit_durations import load_trip_areas
    pages = generate_all(
        records, slugs, load_pokemon_slugs(args.pokemon), load_photos(args.photos), args.output,
        durations=durations,
        trips=trip_summaries(records, load_trip_areas(), durations),
    )
    print(
        f"[generate_municipality_pages] wrote {len(pages)} pages (>= {MIN_MANHOLES}枚) + ranking to "
        f"{args.output.relative_to(ROOT) if args.output.is_relative_to(ROOT) else args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
