#!/usr/bin/env python3
"""/trip/（ポケふた旅の回り方）の特集ページとエリア別ページを生成する。

- エリアは dataset/trip_areas.json に手で登録する（市区町村をまたいでもよい）
- 所要時間・よく回られる順は dataset/visit_durations.json（apps/tools/build_visit_durations.py の集計）に
  同じ地点の組があるときだけ出す
- 特集ページの「まとまっている場所」は、登録していない市区町村から地図の距離だけで選ぶ（実績は使わない）

旅行計画（複数エリアをつなぐ・泊まりの行程）へ広げるときも、このページの下に足していく。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

try:
    from apps.scraper import generate_gallery_pages as gallery
    from apps.scraper import generate_municipality_pages as muni_page
    from apps.scraper import generate_prefecture_pages as pref
    from apps.scraper import rakuten_affiliate as rakuten
    from apps.scraper.manhole_records import (
        clean_pokemons,
        distance_km,
        guide_stop_name,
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
    from apps.scraper.municipalities import build_municipalities, load_slugs
    from apps.scraper.visit_durations import (
        DEFAULT_DURATIONS,
        DEFAULT_TRIP_AREAS,
        TRIP_BASE,
        _date_label,
        duration_range,
        duration_span,
        format_minutes,
        entry_range,
        duration_text,
        mode_hint,
        mode_label,
        farthest_gap_km,
        spread_km,
        travel_mode,
        find_entry,
        MODE_RANK,
        recommended_order,
        recommended_picks,
        load_durations,
        load_trip_areas,
        trip_path,
    )
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    import generate_gallery_pages as gallery
    import generate_municipality_pages as muni_page
    import generate_prefecture_pages as pref
    import rakuten_affiliate as rakuten
    from manhole_records import (
        clean_pokemons,
        distance_km,
        guide_stop_name,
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
    from municipalities import build_municipalities, load_slugs
    from visit_durations import (
        DEFAULT_DURATIONS,
        DEFAULT_TRIP_AREAS,
        TRIP_BASE,
        _date_label,
        duration_range,
        duration_span,
        format_minutes,
        entry_range,
        duration_text,
        mode_hint,
        mode_label,
        farthest_gap_km,
        spread_km,
        travel_mode,
        find_entry,
        MODE_RANK,
        recommended_order,
        recommended_picks,
        load_durations,
        load_trip_areas,
        trip_path,
    )

ROOT = pref.ROOT
DEFAULT_OUTPUT = ROOT / "dist" / "trip"
CARD_THUMB_LIMIT = muni_page.THUMB_LIMIT
IMAGE_DIR = muni_page.IMAGE_DIR
# 「あわせて回る」に出す、ほかのエリアまでの距離（エリアの中心どうしの直線）
NEARBY_TRIP_KM = 80.0
# 特集ページの「まとまっている場所」: ほかの地点からいちばん離れた地点でもこの距離以内
COMPACT_GAP_KM = 3.0

_escape_attr = escape_attr
_json_for_script = json_for_script


def _head(title: str, description: str, canonical: str, json_ld: dict, with_map: bool) -> str:
    # 市区町村ページと同じ head に、trip 用の見た目だけ足す
    head = muni_page._head(title, description, canonical, json_ld, with_map)
    return head.replace("  </style>", f"{TRIP_CSS}{rakuten.CARD_CSS}  </style>", 1)


def card_thumbs_html(records: list[dict], entry: dict | None, image_dir: Path = IMAGE_DIR) -> str:
    """画像が欠けても地図と同じ番号を保つ。"""
    route, _ = area_route(records, entry)
    thumbs = []
    for n, stop in enumerate(route, 1):
        url = pref.tile_image_url(str(stop["id"]), image_dir)
        if url:
            image = pref.card_image(url, size=32, sizes="40px")
            thumbs.append(f'<span class="trip-stop" aria-hidden="true">{image}<b>{n}</b></span>')
            if len(thumbs) == CARD_THUMB_LIMIT:
                break
    if not thumbs:
        return ""
    rest = len(route) - len(thumbs)
    more = f'<span class="stop-thumb-more">+{rest}</span>' if rest else ""
    return f'<span class="stop-thumbs">{"".join(thumbs)}{more}</span>'


def landscape_urls(payload: dict) -> dict[str, str]:
    """tagged-photos.json の風景の写真を、各地点に1枚ずつ。

    by_manhole（場所の分かる写真が先。export_latest_manhole_photos.landscape_rank）の先頭を使う。そこに無い地点
    （代表写真や、雪・ぬいぐるみに入った写真しか無い）は features（全国で新しい300枚）の新しい順で補う。
    """
    urls = {}
    by_manhole = payload.get("by_manhole")
    for manhole_id, groups in by_manhole.items() if isinstance(by_manhole, dict) else ():
        photos = gallery.feature_photos(groups, "landscape") if isinstance(groups, dict) else []
        if photos:
            urls[str(manhole_id)] = gallery.photo_src(photos[0]["id"])
    features = payload.get("features")
    features = features if isinstance(features, dict) else {}
    for photo in gallery.feature_photos(features, "landscape"):
        if photo.get("manhole_id") is not None:
            urls.setdefault(str(photo["manhole_id"]), gallery.photo_src(photo["id"]))
    return urls


def scenery_html(records: list[dict], landscapes: dict[str, str] | None) -> str:
    if landscapes:
        for record in records:
            url = landscapes.get(str(record["id"]))
            if url:
                alt = _escape_attr(f"{_stop_name(record)}周辺の風景")
                return (f'<img class="trip-scene" src="{_escape_attr(url)}" alt="{alt}" '
                        'loading="lazy" decoding="async">')
    return ""


def _visitable(records: list[dict]) -> list[dict]:
    return [
        r for r in records
        if r.get("installed") is not False
        and r.get("status", "active") == "active"
        and isinstance(r.get("lat"), (int, float))
        and isinstance(r.get("lng"), (int, float))
    ]


def area_records(area: dict, by_id: dict[str, dict]) -> list[dict] | None:
    """登録した地点が全部回れる状態のときだけ返す（撤去・未設置・座標なしが混ざったエリアは出さない）。"""
    ids = [str(i) for i in area["manhole_ids"]]
    records = [by_id.get(i) for i in ids]
    if len(ids) < 2 or len(set(ids)) != len(ids) or any(r is None for r in records):
        return None
    if len(_visitable(records)) != len(records):
        return None
    return records


def page_paths(records: list[dict], areas: list[dict]) -> list[str]:
    """出す /trip/ ページのパス（特集ページを含む）。サイトマップと共有する。"""
    by_id = {str(r.get("id", "")): r for r in records}
    paths = [trip_path(a) for a in areas if area_records(a, by_id) is not None]
    return [TRIP_BASE] + paths if paths else []


def has_route_link(route: list[dict]) -> bool:
    """Google マップの順路リンクを出せるか（_route_html と説明文で同じ判定を使う）。"""
    return len(route) >= 2 and max(
        distance_km(a["lat"], a["lng"], b["lat"], b["lng"]) for a, b in zip(route, route[1:])
    ) <= muni_page.ROUTE_LINK_MAX_LEG_KM


def trips_by_manhole(records: list[dict], areas: list[dict], durations: dict) -> dict[str, dict]:
    """マンホールID → その蓋が入っている /trip/ エリアの中身（詳細ページに出す。trip ページと同じ順番・時間）。

    {"path", "name", "count", "route": [records], "legs": [km], "common": bool, "text": 時間と移動の文}
    1つの蓋が複数のエリアに入っていたら、先に登録したエリアを使う。
    """
    by_id = {str(r.get("id", "")): r for r in records}
    out: dict[str, dict] = {}
    for area in areas:
        rs = area_records(area, by_id)
        if rs is None:
            continue
        entry = find_entry(rs, durations)
        route, common = area_route(rs, entry)
        legs = [distance_km(a["lat"], a["lng"], b["lat"], b["lng"]) for a, b in zip(route, route[1:])]
        text = duration_text(rs, durations) or (
            "1日で全部回った人の記録がまだ少ないため、かかる時間の目安はまだありません。" + mode_hint(rs)
        )
        trip = {"path": trip_path(area), "name": area["name"], "count": len(rs),
                "route": route, "legs": legs, "common": common, "text": text}
        for r in rs:
            out.setdefault(str(r["id"]), trip)
    return out


def trip_summaries(records: list[dict], areas: list[dict], durations: dict) -> list[tuple[str, str, int, str]]:
    """ほかのページから /trip/ を紹介するときの一覧。(名前, パス, 枚数, かかる時間の目安)。

    目安のあるエリアを先に、visit_durations.json の並び（回った人が多い順）で。
    """
    by_id = {str(r.get("id", "")): r for r in records}
    rank = {",".join(e["manhole_ids"]): i for i, e in enumerate(durations.get("entries", []))}
    out = []
    for area in areas:
        rs = area_records(area, by_id)
        if rs is None:
            continue
        entry = find_entry(rs, durations)
        time = entry_range(entry) if entry else ""
        order = rank.get(",".join(entry["manhole_ids"]), len(rank)) if entry else len(rank) + 1
        out.append((order, (area["name"], trip_path(area), len(rs), time)))
    return [item for _, item in sorted(out, key=lambda t: t[0])]


def area_route(records: list[dict], entry: dict | None) -> tuple[list[dict], bool]:
    """(順番, よく回られる順かどうか)。集計に順番が無ければ直線距離の合計が最短の順。"""
    order = (entry or {}).get("common_order")
    by_id = {str(r["id"]): r for r in records}
    if order and set(order) == set(by_id):
        return [by_id[i] for i in order], True
    return muni_page.shortest_route(records), False


def _centroid(records: list[dict]) -> tuple[float, float]:
    return (
        sum(r["lat"] for r in records) / len(records),
        sum(r["lng"] for r in records) / len(records),
    )


def _title(area: dict, count: int) -> str:
    return f"{area['name']}のポケふた{count}枚を回る"


def _short_stop_name(area: dict, record: dict, route: list[dict] | None = None) -> str:
    """文の中の地点名。全地点が同じ語で始まる（「京都市 円山公園」「京都市 岡崎公園」）なら、その語を外す。"""
    name = _stop_name(record)
    head = name.split(" ", 1)
    if len(head) < 2:
        return name
    names = [_stop_name(r) for r in (route or [record])]
    if all(n.startswith(head[0] + " ") for n in names):
        return head[1]
    return name


def _description_route_phrase(common: bool, entry: dict | None, minutes: list[int | None]) -> str:
    """説明文の「何が載っているか」。撮影記録の順路が無いエリア（能登・小笠原）では「よく回られる」と書かない。"""
    order = "よく回られる順番" if common and entry else "回る順番の目安"
    return f"{order}と区間ごとの時間。" if any(m is not None for m in minutes) else f"{order}。"


def _howto_title(area: dict, count: int) -> str:
    """ページの見出し。検索の「◯◯ ポケふた 回り方」に合わせる（JSON-LD やカードの名前は _title のまま）。"""
    return f"{area['name']}のポケふた{count}枚の回り方"


# 「回り方のコツ」で「続けて歩ける」と書く区間の直線距離
HOWTO_WALK_PAIR_KM = 1.5
# 「いちばん時間がかかりやすい区間」を書く最短の時間（分）
HOWTO_SLOW_LEG_MIN = 15


def howto_sentences(
    area: dict, records: list[dict], route: list[dict], common: bool,
    entry: dict | None, durations: dict | None,
) -> list[str]:
    """「回り方のコツ」の文。順番・所要時間・距離・区間の時間から作る。

    手で書いた文は trip_areas.json の caution（予約制の施設の中の1枚など、行く前に必ず知っておくこと）だけで、先頭に置く。
    """
    first, last = _short_stop_name(area, route[0], route), _short_stop_name(area, route[-1], route)
    out = [area["caution"]] if area.get("caution") else []
    out.append(
        f"{first}から回り始めて{last}で終える順番が、いちばん多く回られています（逆回りも含む）。"
        if common and entry else
        f"{first}から{last}へ、直線距離の合計が短くなる順に回るのがおすすめです。"
    )
    if entry and entry.get("measured_label"):
        out.append(
            f"{entry['measured_label']}を回った人は、たいてい"
            f"{duration_span(entry['p25_minutes'], entry['p75_minutes'])}ほどかかっています。"
        )
    elif entry:
        out.append(
            f"全{len(route)}か所を1日で回った人は、たいてい"
            f"{duration_span(entry['p25_minutes'], entry['p75_minutes'])}ほどかかっています。"
        )
    if area.get("mode_label"):
        out.append(f"移動は{area['mode_label']}が目安です。")
    else:
        out.append(mode_hint(records))
    legs = [distance_km(a["lat"], a["lng"], b["lat"], b["lng"]) for a, b in zip(route, route[1:])]
    if not area.get("mode_label") and travel_mode(records) != "walk":
        near = [i for i, km in enumerate(legs) if km <= HOWTO_WALK_PAIR_KM]
        if near:
            i = min(near, key=lambda j: legs[j])
            out.append(
                f"{_short_stop_name(area, route[i], route)}と{_short_stop_name(area, route[i + 1], route)}は"
                f"{muni_page._leg_label(legs[i]).replace('次まで', '').replace('次は', '')}なので、続けて歩いて回れます。"
            )
    minutes = leg_minutes(route, durations, area)
    timed = [(m, i) for i, m in enumerate(minutes) if m is not None]
    # 全区間の時間がそろっているときだけ比べる（指宿のように集計の無い区間があると「いちばん」と言えない）。
    # 区間の差が無い・どこも短いエリア（町田は全部5分）でも書かない
    if (len(timed) >= 2 and len(timed) == len(minutes)
            and max(timed)[0] >= HOWTO_SLOW_LEG_MIN and max(timed)[0] > min(timed)[0]):
        m, i = max(timed)
        out.append(
            f"いちばん時間がかかりやすいのは{_short_stop_name(area, route[i], route)}から{_short_stop_name(area, route[i + 1], route)}までで、"
            f"次の1枚を撮るまで約{format_minutes(m)}です。"
        )
    return out


def _howto_html(
    area: dict, records: list[dict], route: list[dict], common: bool,
    entry: dict | None, durations: dict | None,
) -> str:
    items = "".join(
        f"<li>{escape(s)}</li>"
        for s in howto_sentences(area, records, route, common, entry, durations)
    )
    return (
        '<section class="visit-guide trip-howto" aria-labelledby="howto-heading">'
        f'<h2 id="howto-heading">{escape(area["name"])}のポケふたの回り方のコツ</h2>'
        f'<ul class="howto-list">{items}</ul></section>'
    )


# ヒーローに並べる風景写真の枚数（縮小版は 300px 幅なので、大きく1枚より小さく数枚）
HERO_SCENE_LIMIT = 4


def hero_scenes_html(route: list[dict], landscapes: dict[str, str] | None, area: dict | None = None) -> str:
    """回る順に、各地点の周辺の風景を1枚ずつ（写真のある地点だけ。2枚未満なら出さない）。"""
    if not landscapes:
        return ""
    figures = []
    for n, record in enumerate(route, 1):
        url = landscapes.get(str(record["id"]))
        if not url:
            continue
        name = _short_stop_name(area or {}, record, route)
        figures.append(
            f'<figure><img src="{_escape_attr(url)}" alt="{_escape_attr(_stop_name(record) + "周辺の風景")}" '
            'loading="lazy" decoding="async" width="300" height="400">'
            f'<figcaption><b>{n}</b>{escape(name)}</figcaption></figure>'
        )
        if len(figures) == HERO_SCENE_LIMIT:
            break
    if len(figures) < 2:
        return ""
    return f'<div class="hero-scenes" aria-label="ルートの風景">{"".join(figures)}</div>'


def _stop_name(record: dict) -> str:
    return guide_stop_name(record)


def leg_minutes(route: list[dict], durations: dict | None, area: dict | None = None) -> list[int | None]:
    """区間ごとの時間（分）。visit_durations.json の next の「A を撮ってから次に B を撮るまで」の中央値。

    向きのある集計なので、B→A の値は A→B に使わない（集計に無い区間は None）。
    移動だけでなく寄り道や食事も入る。
    trip_areas.json の duration（一部の地点の時間だけ出すエリア。宇治の館内の1枚など）があれば、
    その地点どうしの区間だけ出す（予約待ちの時間を区間の目安に見せないため）。
    """
    next_stops = (durations or {}).get("next") or {}
    partial = (area or {}).get("duration")
    measured = {str(i) for i in partial["manhole_ids"]} if partial else None
    out: list[int | None] = []
    for a, b in zip(route, route[1:]):
        if measured is not None and not {str(a["id"]), str(b["id"])} <= measured:
            out.append(None)
            continue
        hits = [s["median_minutes"] for s in next_stops.get(str(a["id"]), []) if str(s.get("id")) == str(b["id"])]
        out.append(hits[0] if hits else None)
    return out


def _leg_html(km: float, minutes: int | None) -> str:
    distance = muni_page._leg_label(km)
    if minutes is None:
        return f'<span class="route-leg">{distance}</span>'
    # 「次まで直線約3.8km」→「次まで約1時間10分（直線約3.8km）」
    detail = "すぐ近く" if km < 0.1 else distance.replace("次まで", "")
    return (
        f'<span class="route-leg">次まで約{format_minutes(minutes)}'
        f'<small>（{detail}）</small></span>'
    )


def _route_html(
    area: dict, route: list[dict], common: bool, entry: dict | None,
    landscapes: dict[str, str] | None = None, durations: dict | None = None,
) -> str:
    legs = [distance_km(a["lat"], a["lng"], b["lat"], b["lng"]) for a, b in zip(route, route[1:])]
    minutes = leg_minutes(route, durations, area)
    items = "".join(
        f'<li>{scenery_html([r], landscapes)}<a href="#manhole-{_escape_attr(str(r["id"]))}" data-track="trip_stop_click" '
        f'data-surface="route" data-destination="manhole_list" data-position="{i + 1}" '
        f'data-content-id="{_escape_attr(str(r["id"]))}">{escape(_stop_name(r))}</a>'
        f'<span>{escape(str(r.get("address") or ""))}</span>'
        + (_leg_html(legs[i], minutes[i]) if i < len(legs) else "")
        + "</li>"
        for i, r in enumerate(route)
    )
    lead = (
        "写真の撮影記録で多かった順路です（逆回りを含む）。"
        if common and entry else "各地点を直線で結び、総距離が短くなる順に巡るコースです。"
    )
    lead += f" 各区間の合計は直線で約{sum(legs):.1f}kmです。"
    if any(m is not None for m in minutes):
        lead += (
            " 区間の時間は、その1枚を撮ってから次の1枚を撮るまでの時間の中央値です。"
            "移動のほか、寄り道や食事の時間も入ります。"
        )
    links = ""
    if has_route_link(route):
        segments = muni_page._route_segments(route)
        for position, (first, last) in enumerate(segments, start=1):
            label = (
                "Google マップでルートを見る" if len(segments) == 1
                else f"Google マップで{first + 1}番から{last + 1}番までのルートを見る"
            )
            links += (
                f'<a class="inline-link" href="{_escape_attr(muni_page._google_route_url(route[first:last + 1]))}" '
                'target="_blank" rel="noopener noreferrer" data-track="trip_route_open" '
                f'data-surface="route" data-destination="google_maps_route" data-position="{position}">{label}</a>'
            )
    return (
        '<section id="route" class="visit-guide" aria-labelledby="route-heading">'
        f'<h2 id="route-heading">{"人気のルート" if common else "回る順番"}</h2>'
        f'<p>{escape(lead)}</p>'
        f'<ol class="route-stops">{items}</ol>'
        f'<div class="municipality-actions">{links}'
        '<a class="inline-link" href="#prefecture-map" data-track="trip_map_click" '
        'data-surface="route" data-destination="trip_map">地図で見る</a></div>'
        '<p class="route-note">実際の道のりや交通手段は地図アプリで、'
        '営業時間は各施設の公式サイトでご確認ください。</p>'
        '</section>'
    )


def _access_html(area: dict) -> str:
    """アクセス（trip_areas.json の access）を1行ずつ。公式の案内で確かめた内容だけを手で書く。"""
    access = area.get("access") or {}
    rows = []
    if access.get("train"):
        rows.append(("🚃 電車", escape(access["train"])))
    if access.get("car"):
        rows.append(("🚗 車", escape(access["car"])))
    if access.get("boat"):
        rows.append(("⛴ 船", escape(access["boat"])))
    parking = [
        f'{escape(p["name"])}（{"・".join(escape(x) for x in (p.get("kind"), p.get("fee"), p.get("note")) if x)}）'
        for p in access.get("parking") or []
        if p.get("name")
    ]
    if parking:
        rows.append(("🅿 駐車場", "、".join(parking)))
    if access.get("note"):
        rows.append(("⚠ 注意", escape(access["note"])))
    if not rows:
        return ""
    body = "".join(f"<li><strong>{label}</strong> {text}</li>" for label, text in rows)
    sources = "・".join(
        f'<a href="{_escape_attr(s["url"])}" target="_blank" rel="noopener noreferrer" '
        'data-track="trip_source_click" data-surface="access" data-destination="travel_source">'
        f'{escape(s["label"])}</a>'
        for s in access.get("sources") or []
        if s.get("url", "").startswith("https://")
    )
    checked = access.get("checked_on", "")
    return (
        '<section id="access" class="visit-guide" aria-labelledby="access-heading">'
        '<h2 id="access-heading">アクセス</h2>'
        f'<ul class="access-list">{body}</ul>'
        + (
            f'<p class="visit-guide-sources">出典：{sources}'
            + (f'（確認日：<time datetime="{_escape_attr(checked)}">{escape(checked)}</time>）' if checked else "")
            + "</p>"
            if sources else ""
        )
        + '</section>'
    )


def _plans_html(area: dict) -> str:
    """観光とあわせた回り方（trip_areas.json の plans、任意）。公式の案内で確かめた時間だけを手で書く。"""
    plans = area.get("plans") or {}
    items = [i for i in plans.get("items") or [] if i.get("title") and i.get("text")]
    if not items:
        return ""
    body = "".join(
        f"<li><strong>{escape(i['title'])}</strong> {escape(i['text'])}</li>" for i in items
    )
    sources = "・".join(
        f'<a href="{_escape_attr(s["url"])}" target="_blank" rel="noopener noreferrer" '
        'data-track="trip_source_click" data-surface="plans" data-destination="travel_source">'
        f'{escape(s["label"])}</a>'
        for s in plans.get("sources") or []
        if s.get("url", "").startswith("https://")
    )
    checked = plans.get("checked_on", "")
    return (
        '<section id="plans" class="visit-guide" aria-labelledby="plans-heading">'
        f'<h2 id="plans-heading">{escape(plans.get("heading") or "観光もするなら")}</h2>'
        + (f'<p>{escape(plans["intro"])}</p>' if plans.get("intro") else "")
        + f'<ul class="access-list">{body}</ul>'
        + (
            f'<p class="visit-guide-sources">出典：{sources}'
            + (f'（確認日：<time datetime="{_escape_attr(checked)}">{escape(checked)}</time>）' if checked else "")
            + "</p>"
            if sources else ""
        )
        + '</section>'
    )


def _affiliate_html(area: dict, pref_slug: str) -> str:
    """エリアの県の宿とレンタカーを楽天トラベルで探すリンク（広告）。スマホだけ（PC は _affiliate_card_html）。"""
    return rakuten.block_html(
        f"{area['name']}のポケふた旅に", event="trip_affiliate_click", surface="trip_area",
        prefecture=area["prefecture"], pref_slug=pref_slug,
        hotel_area=rakuten.TRIP_HOTEL_AREAS.get(area["slug"], ""), place=area["name"],
        car=area["slug"] not in rakuten.NO_CAR_TRIPS, sp_only=True,
    )


def _affiliate_card_html(area: dict, pref_slug: str, route: list[dict]) -> str:
    """PC だけの写真つきの楽天トラベルのカード。「かかる時間」のすぐ下（計画を立てているところ）に置く。
    写真は回る順で最初に写真のある蓋。surface を trip_area_card にして文字の枠（trip_area）と分けて数える。"""
    car = area["slug"] not in rakuten.NO_CAR_TRIPS
    image_url, image_alt = "", ""
    for record in route:
        url = pref.tile_image_url(str(record["id"]), IMAGE_DIR)
        if url:
            image_url, image_alt = url, f"{manhole_name(record)}のポケふた"
            break
    return rakuten.card_html(
        f"{area['name']}に泊まってポケふた旅",
        f"楽天トラベルで宿{'とレンタカー' if car else ''}を探す",
        event="trip_affiliate_click", surface="trip_area_card",
        prefecture=area["prefecture"], pref_slug=pref_slug,
        image_url=image_url, image_alt=image_alt,
        hotel_area=rakuten.TRIP_HOTEL_AREAS.get(area["slug"], ""), place=area["name"], car=car,
    )


def _hero_photos_html(route: list[dict]) -> str:
    """PC のヒーローの右に並べる蓋の写真（県ページのヒーローと同じ部品）。スマホでは TRIP_CSS で隠す。
    隠したスマホで4枚を読み込まないよう loading="lazy" を付ける（display: none の遅延読み込み画像は取得されない）。"""
    photos = pref._hero_photos(route)
    if not photos:
        return ""
    photos = photos.replace("prefecture_manhole_click", "trip_manhole_click").replace("<img ", '<img loading="lazy" ')
    return f'<div class="hero-side">{photos}</div>'


def _trip_time_note(durations: dict) -> str:
    date = _date_label(str(durations.get("measured_on", "")))
    stamp = f"（{escape(date)}時点）" if date else ""
    return (
        '<p class="visit-duration-note">ポケふた写真館の撮影記録に基づく、最初の1枚から最後の1枚までの時間です。'
        '所要時間の目安は、記録を短い順に並べたときの中央50％です'
        f'{stamp}。出発地点までの移動時間は含みません。</p>'
    )


def _time_html(area: dict, records: list[dict], entry: dict | None, durations: dict) -> str:
    mode = escape(mode_label(area, records))
    transport = f'<p>コース全体の移動手段：{mode}</p>'
    if entry:
        scope = entry.get("measured_label") or f"全{len(records)}か所"
        time = duration_range(entry["p25_minutes"], entry["p75_minutes"])
        body = (
            f'<p class="visit-duration">{escape(scope)}で{time}</p>{transport}'
            + _trip_time_note(durations)
        )
    else:
        body = transport + '<p>撮影記録が少ないため、所要時間は未掲載です。</p>'
    return (
        '<section class="visit-guide" aria-labelledby="time-heading">'
        '<h2 id="time-heading">所要時間と移動手段</h2>'
        f'{body}</section>'
    )


def _nearby_html(area: dict, records: list[dict], others: list[tuple[dict, list[dict]]]) -> str:
    here = _centroid(records)
    near = []
    for other, other_records in others:
        if other["slug"] == area["slug"]:
            continue
        there = _centroid(other_records)
        km = distance_km(here[0], here[1], there[0], there[1])
        if km <= NEARBY_TRIP_KM:
            near.append((km, other, other_records))
    if not near:
        return ""
    links = "".join(
        f'<a href="{_escape_attr(trip_path(o))}" data-track="trip_nearby_click" data-surface="nearby" '
        f'data-destination="{_escape_attr(o["slug"])}">{escape(o["name"])} {len(rs)}枚'
        f'<small>直線約{km:.0f}km</small></a>'
        for km, o, rs in sorted(near, key=lambda t: t[0])
    )
    return (
        '<section aria-labelledby="nearby-heading">'
        '<h2 id="nearby-heading">あわせて回るなら</h2>'
        '<p>距離はエリアの中心から中心までの直線距離です。</p>'
        f'<div class="related-links">{links}</div></section>'
    )


def build_area_page(
    area: dict,
    records: list[dict],
    durations: dict,
    photos: dict[str, dict],
    all_areas: list[tuple[dict, list[dict]]],
    municipality_paths: dict[str, tuple[str, str]],
    landscapes: dict[str, str] | None = None,
) -> str:
    entry = find_entry(records, durations)
    route, common = area_route(records, entry)
    count = len(records)
    pref_slug = pref.PREFECTURE_SLUGS[area["prefecture"]]
    path = trip_path(area)
    canonical = f"{BASE_URL}{path}"
    title = f"{_howto_title(area, count)}｜順番と所要時間｜ポケふた旅"
    time_phrase = (
        f"所要時間は{entry_range(entry)}。"
        if entry else ""
    )
    # 検索結果の説明。行く前に必ず知っておくこと（caution）があれば、それを先に出す
    description = (
        f"{area['prefecture']}・{area['name']}のポケふた{count}枚の回り方。"
        f"{area.get('caution') or _description_route_phrase(common, entry, leg_minutes(route, durations, area))}"
        f"{time_phrase}移動の目安は{mode_label(area, records)}。"
        f"{'Google マップの経路案内付き。' if has_route_link(route) else '各地点の位置は地図で確認できます。'}"
    )
    map_points = [
        {
            "id": str(r["id"]),
            "lat": r["lat"],
            "lng": r["lng"],
            "name": manhole_name(r),
            "pokemons": clean_pokemons(r),
            "is_preinstall": False,
            "photo_url": pref._photo_asset_url(r, photos[str(r["id"])]) if str(r["id"]) in photos else "",
            "order": i,
        }
        for i, r in enumerate(route, start=1)
    ]
    manhole_html = muni_page._to_municipality_events(pref._manhole_cards(route, photos, pref_slug, keep_order=True))
    manhole_html = manhole_html.replace("municipality_", "trip_")
    keys = sorted({f"{r.get('prefecture')}/{r.get('city')}" for r in records})
    muni_links = "".join(
        f'<a class="inline-link" href="{_escape_attr(municipality_paths[k][1])}" '
        'data-track="trip_municipality_click" data-surface="related" '
        f'data-destination="municipality">{escape(municipality_paths[k][0])}のページ</a>'
        for k in keys if k in municipality_paths
    )
    trip = {
        "@type": "TouristTrip",
        "name": _title(area, count),
        "description": description,
        "url": canonical,
        "itinerary": {
            "@type": "ItemList",
            "numberOfItems": count,
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": i,
                    "item": {
                        "@type": "TouristAttraction",
                        "name": f"{manhole_name(r)}のポケふた",
                        "url": f"{BASE_URL}/manholes/{quote(str(r['id']))}/",
                    },
                }
                for i, r in enumerate(route, start=1)
            ],
        },
    }
    json_ld = {
        "@context": "https://schema.org",
        "@graph": [
            trip,
            breadcrumb_list([
                ("ポケふた図鑑", f"{BASE_URL}/"),
                ("ポケふた旅", f"{BASE_URL}{TRIP_BASE}"),
                (area["name"], canonical),
            ]),
        ],
    }
    return _head(title, description, canonical, json_ld, with_map=True) + f"""<body>
  <main class="page">
    <nav class="breadcrumb" aria-label="パンくず">
      <a href="/">ポケふた図鑑</a><span>›</span>
      <a href="{TRIP_BASE}">ポケふた旅</a><span>›</span>
      <span>{escape(area['name'])}</span>
    </nav>
    <header class="hero trip-area-hero">
      <div class="hero-main">
        <p class="hero-kicker">ポケふた旅 {escape(area['prefecture'])}</p>
        <h1>{escape(_howto_title(area, count))}</h1>
        {f"<p>{escape(area['intro'])}</p>" if area.get('intro') else ""}
        <div class="hero-actions">
          <a class="button primary" href="#route" data-track="trip_route_click"
            data-surface="hero" data-destination="route">回る順番を見る</a>
          <a class="button tertiary" href="#prefecture-map" data-track="trip_map_click"
            data-surface="hero" data-destination="trip_map">地図で見る</a>
        </div>
        {hero_scenes_html(route, landscapes, area)}
      </div>
      {_hero_photos_html(route)}
    </header>

    {_howto_html(area, records, route, common, entry, durations)}

    {_time_html(area, records, entry, durations)}

    {_affiliate_card_html(area, pref_slug, route)}

    {_route_html(area, route, common, entry, landscapes, durations)}

    {_access_html(area)}

    {_plans_html(area)}

    {_affiliate_html(area, pref_slug)}

    <section aria-labelledby="map-heading">
      <h2 id="map-heading">{escape(area['name'])}のポケふたマップ</h2>
      <div id="prefecture-map"></div>
    </section>

    <section id="manhole-list" aria-labelledby="manhole-heading">
      <h2 id="manhole-heading">このルートのポケふた</h2>
      <div class="manhole-grid">{manhole_html}</div>
    </section>

    {_nearby_html(area, records, all_areas)}

    <section aria-labelledby="related-heading">
      <h2 id="related-heading">{escape(area['prefecture'])}のポケふた</h2>
      <div class="municipality-actions">
        <a class="inline-link" href="/prefectures/{quote(pref_slug)}/" data-track="trip_prefecture_click"
          data-surface="related" data-destination="{_escape_attr(pref_slug)}">{escape(area['prefecture'])}のページ</a>
        {muni_links}
        <a class="inline-link" href="{TRIP_BASE}" data-track="trip_index_click"
          data-surface="related" data-destination="trip_index">ほかのポケふた旅</a>
      </div>
    </section>
    <footer><a href="{TRIP_BASE}">ポケふた旅の一覧へ戻る</a></footer>
  </main>
{_analytics_script(path, "trip", pref_slug)}  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
    integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
{pref._map_script(map_points, campaign_params(pref_slug), "trip", "trackTripEvent")}
</body>
</html>
"""


def hero_answer(hero_areas: list[tuple[dict, list[dict]]]) -> str:
    """「ポケふたの回りやすい県は？」への1文。ヒーローのカードと同じエリアを同じ順で挙げる（選び方は /trip/ の方針のまま）。"""
    # 時間はすぐ下のカードに出るので、ここは名前と枚数だけ（宇治の「（宇治川沿いの2か所）」で括弧が重なるため）
    parts = [f"{area['name']}（{area['prefecture']}・{len(records)}枚）" for area, records in hero_areas]
    return f"1日で回りやすいのは、{'、'.join(parts)}など。"


def _analytics_script(page_path: str, page_type: str, prefecture_slug: str = "") -> str:
    context = {"page_path": page_path, "site_type": "map", "page_type": page_type}
    if prefecture_slug:
        context["prefecture"] = prefecture_slug
    defaults = {"event_category": "trip", "surface": f"{page_type}_page"}
    return f"""  <script src="/assets/analytics.js?v=20261018a"></script>
  <script>
    window.PokefutaAnalytics.init({_json_for_script(context)});
    const tripEventDefaults = {_json_for_script(defaults)};
    function trackTripEvent(name, params) {{
      window.PokefutaAnalytics.trackEvent(name, Object.assign({{}}, tripEventDefaults, params || {{}}));
    }}
    window.PokefutaAnalytics.bindClickTracking(tripEventDefaults, {{ detail: true }});
  </script>
"""


def compact_places(
    records: list[dict], slugs: dict[str, str], taken: set[frozenset[str]], durations: dict | None = None
) -> list[tuple[str, str, int, float, str]]:
    """登録していない市区町村のうち、地点が近くにまとまっているところ。

    (名前, リンク先, 枚数, 合計km, かかる時間の目安)。目安は集計にあるときだけ（無ければ空）。
    """
    out = []
    for m in build_municipalities(records, slugs):
        points = _visitable(m.records)
        if len(points) < 2 or frozenset(str(r["id"]) for r in points) in taken:
            continue
        if farthest_gap_km(points) > COMPACT_GAP_KM:
            continue
        route = muni_page.shortest_route(points)
        total = sum(
            distance_km(a["lat"], a["lng"], b["lat"], b["lng"]) for a, b in zip(route, route[1:])
        )
        link = m.path or f"/prefectures/{quote(m.prefecture_slug)}/"
        entry = find_entry(points, durations or {})
        time = entry_range(entry) if entry else ""
        out.append((f"{m.prefecture} {m.name}", link, len(points), total, time))
    return sorted(out, key=lambda t: (-t[2], t[3]))


def build_index_page(
    areas: list[tuple[dict, list[dict]]], durations: dict, compact: list[tuple[str, str, int, float, str]],
    landscapes: dict[str, str] | None = None,
) -> str:
    # 検索の「ポケふた 回り方」「ポケふたの回りやすい県」に合わせる（2026-12-29）
    title = "ポケふたの回り方｜1日で回れるエリア別ルートと所要時間｜ポケふた図鑑"
    description = (
        "ポケふた（ポケモンマンホール）の回り方を、1日で回れるエリア別に。"
        "よく回られる順番と所要時間、移動手段の目安。"
    )
    canonical = f"{BASE_URL}{TRIP_BASE}"

    # travel_mode は全点ペアの距離計算なので、エリアごとに1回だけ求める
    modes = {a["slug"]: travel_mode(rs) for a, rs in areas}

    def card(area: dict, records: list[dict]) -> str:
        entry = find_entry(records, durations)
        mode = mode_label(area, records)
        time = (
            f'<strong>{escape(entry_range(entry))}</strong>'
            if entry else '<strong>所要時間は未掲載</strong>'
        )
        return (
            f'<a class="trip-card" href="{_escape_attr(trip_path(area))}" data-track="trip_card_click" '
            f'data-surface="trip_index" data-destination="{_escape_attr(area["slug"])}">'
            f'{scenery_html(records, landscapes)}'
            f'<span class="trip-pref">{escape(area["prefecture"])}</span>'
            f'<span class="trip-name">{escape(area["name"])} {len(records)}枚</span>'
            f'{card_thumbs_html(records, entry)}'
            f'{time}<small>移動手段：{escape(mode)}</small></a>'
        )

    # 一覧は 徒歩 → バス・自転車 → 車 の順。同じ移動手段では回った人が多い順（トップのルートと同じ順）
    measured = recommended_order(areas, durations)
    pending = [(a, rs) for a, rs in areas if not find_entry(rs, durations)]
    pending.sort(key=lambda t: MODE_RANK[modes[t[0]["slug"]]])
    def pick(area: dict, records: list[dict]) -> str:
        entry = find_entry(records, durations)
        return (
            f'<a class="hero-pick" href="{_escape_attr(trip_path(area))}" data-track="trip_card_click" '
            f'data-surface="trip_hero" data-destination="{_escape_attr(area["slug"])}">'
            # 県名とエリア名、所要時間と移動手段をそれぞれ1行にまとめる（スマホで縦に伸びていた）
            f'<span class="pick-line"><span>{escape(area["prefecture"])}</span>'
            f'<b>{escape(area["name"])} {len(records)}枚</b></span>'
            f'{card_thumbs_html(records, entry)}'
            f'<span class="pick-line"><strong>{escape(entry_range(entry))}</strong>'
            f'<small>{escape(mode_label(area, records))}</small></span></a>'
        )

    # 車中心のエリアは下の一覧だけに残す。トップの「1日で回るルート」も同じ選び方
    hero_areas = recommended_picks(areas, durations, 3)
    picks_html = (
        f'<p class="hero-answer">{escape(hero_answer(hero_areas))}</p>'
        f'<div class="hero-picks">{"".join(pick(a, rs) for a, rs in hero_areas)}</div>' if hero_areas else ""
    )
    pending_html = (
        '<section aria-labelledby="pending-heading"><h2 id="pending-heading">その他のエリア</h2>'
        '<p>撮影記録が少ないため、所要時間は未掲載です。</p>'
        f'<div class="trip-grid">{"".join(card(a, rs) for a, rs in pending)}</div></section>'
        if pending else ""
    )
    compact_html = (
        '<section aria-labelledby="compact-heading"><h2 id="compact-heading">ポケふたが集まる街</h2>'
        '<p>どのポケふたからも、'
        f'直線{COMPACT_GAP_KM:.0f}km以内に別のポケふたがあります。</p><ul class="compact-list">'
        + "".join(
            f'<li><a href="{_escape_attr(link)}" data-track="trip_compact_click" data-surface="compact" '
            f'data-destination="place">{escape(name)}</a><span>{n}枚・直線で合計約{km:.1f}km'
            f'{f"・所要時間{escape(time)}" if time else ""}</span></li>'
            for name, link, n, km, time in compact
        )
        + "</ul></section>"
        if compact else ""
    )
    json_ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "description": description,
        "url": canonical,
        "mainEntity": {
            "@type": "ItemList",
            "numberOfItems": len(areas),
            "itemListElement": [
                {"@type": "ListItem", "position": i, "name": _title(a, len(rs)),
                 "url": f"{BASE_URL}{trip_path(a)}"}
                for i, (a, rs) in enumerate(measured + pending, start=1)
            ],
        },
        "breadcrumb": breadcrumb_list([
            ("ポケふた図鑑", f"{BASE_URL}/"),
            ("ポケふた旅", canonical),
        ]),
    }
    return _head(title, description, canonical, json_ld, with_map=False) + f"""<body>
  <main class="page">
    <nav class="breadcrumb" aria-label="パンくず">
      <a href="/">ポケふた図鑑</a><span>›</span><span>ポケふた旅</span>
    </nav>
    <header class="hero">
      <div class="hero-main">
        <h1>ポケふたの回り方</h1>
      </div>
      {picks_html}
    </header>

    <section aria-labelledby="measured-heading">
      <h2 id="measured-heading">エリア別のルートと所要時間</h2>
      <div class="trip-grid">{"".join(card(a, rs) for a, rs in measured)}</div>
      {_trip_time_note(durations) if measured else ""}
    </section>

    {pending_html}

    {compact_html}
    <aside class="trip-affiliate" aria-label="広告">
      <small>広告</small>
      <span data-track="trip_affiliate_click" data-surface="trip_index" data-destination="rakuten_travel">
        <a href="https://hb.afl.rakuten.co.jp/hgc/59e54b6b.42820fd9.59e54b6c.866c5f88/_RTLink159064?pc=https%3A%2F%2Ftravel.rakuten.co.jp%2Fyado%2Fjapan.html&amp;link_type=text&amp;ut=eyJwYWdlIjoidXJsIiwidHlwZSI6InRleHQiLCJjb2wiOjF9"
           target="_blank" rel="nofollow sponsored noopener" style="word-wrap:break-word;">旅先の宿を楽天トラベルで探す</a>
      </span>
    </aside>
  </main>
{_analytics_script(TRIP_BASE, "trip_index")}</body>
</html>
"""


TRIP_CSS = """
    /* 一覧の冒頭は見出し・答えの1文・カードだけにして、押す所まで早く届かせる（2026-12-29）。
       「ポケふた旅」はパンくずと下タブに出ているので見出しの上には重ねない。イラストと番号の説明も外した */
    .hero:not(.trip-area-hero)::after { display: none; }
    /* 一覧のヒーローは 見出し→答えの1文→カード を詰めて並べ、カードは押せる塊に見せる（PC で隙間が目立っていた） */
    .hero:not(.trip-area-hero) { gap: 10px; }
    .hero:not(.trip-area-hero) h1 { margin-bottom: 0; }
    .hero:not(.trip-area-hero) .hero-answer { margin: 6px 0 12px; }
    .hero:not(.trip-area-hero) .hero-pick {
      border: 1px solid rgba(93,67,35,.12); border-radius: 14px; background: rgba(255,255,255,.75);
    }
    .hero-pick .pick-line { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 8px; }
    /* 県名の小さい字（.hero-pick > span:first-child）は1行目の中の県名にだけ効かせる */
    .hero-pick > .pick-line:first-child { color: inherit; font-size: inherit; font-weight: inherit; }
    .hero-pick .pick-line > span { color: #75685c; font-size: .75rem; font-weight: 800; }
    .trip-card .trip-scene { width: 100%; aspect-ratio: 2; object-fit: cover; border-radius: 9px; margin-bottom: 6px; }
    .trip-stop { display: flex; position: relative; margin: 6px 3px 0 0; }
    .trip-stop b, .route-stops li::before {
      background: #6b3898; color: white; border-radius: 50%; text-align: center;
      box-shadow: 0 0 0 2px white; font-weight: 850;
    }
    .stop-thumbs .trip-stop b { position: absolute; left: -2px; top: -5px;
      font-size: 11px; width: 16px; line-height: 16px; }
    .route-stops { counter-reset: stop; list-style: none; padding-left: 0; gap: 16px; }
    .route-stops li { position: relative; counter-increment: stop; padding-left: 46px; }
    .route-stops li::before { content: counter(stop); position: absolute; left: 9px; top: 9px;
      width: 28px; line-height: 28px; }
    .route-stops li:not(:last-child)::after { content: "↓"; position: absolute; bottom: -17px;
      left: 16px; color: #6b3898; line-height: 18px; font-weight: bold; }
    .route-stops .trip-scene { float: right; width: min(40%, 180px); aspect-ratio: 3/4;
      object-fit: cover; margin-left: 10px; border-radius: 10px; }
    .route-stops li:has(.trip-scene) { min-height: 150px; }
    .route-stops .route-leg small { font-weight: 600; color: #62564a; }
    .howto-list { margin: 8px 0 0; padding-left: 1.2em; display: grid; gap: 6px; line-height: 1.7; }
    .hero-scenes { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin-top: 14px; max-width: 520px; }
    .hero-scenes figure { margin: 0; min-width: 0; }
    .hero-scenes img { display: block; width: 100%; height: auto; aspect-ratio: 3/4; object-fit: cover; border-radius: 10px; }
    .hero-scenes figcaption { margin-top: 4px; font-size: .74rem; color: #62564a; white-space: nowrap;
      overflow: hidden; text-overflow: ellipsis; }
    .hero-scenes figcaption b { display: inline-block; min-width: 16px; margin-right: 3px; border-radius: 8px;
      background: #6b3898; color: white; text-align: center; font-size: .7rem; line-height: 16px; }
    @media (max-width: 439px) {
      .hero-scenes { grid-template-columns: repeat(3, minmax(0, 1fr)); }
      .hero-scenes figure:nth-child(4) { display: none; }
    }
    /* ヒーローの右の蓋の写真は PC だけ（スマホは見出しと「回る順番を見る」を1画面目に残す） */
    @media (max-width: 700px) {
      .trip-area-hero .hero-side { display: none; }
    }
    /* 地図ピンに重ねる「回る順番」の番号（回る順番のリストと同じ数字） */
    .map-order { position: absolute; top: -8px; left: -8px; min-width: 22px; height: 22px; padding: 0 5px;
      border: 2px solid white; border-radius: 11px; background: #6b3898; color: white; font-size: .78rem;
      font-weight: 900; line-height: 18px; text-align: center; box-shadow: 0 1px 4px rgba(32,27,22,.45);
      pointer-events: none; box-sizing: border-box; }
    .hero-picks { grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr)); }
    .hero-pick { min-width: 0; overflow-wrap: anywhere; }
    @media (max-width: 700px) {
      .hero-picks { margin: 16px 0 0; }
      .hero-pick .stop-thumbs img { width: 32px; height: 32px; }
    }
    /* 1列に積まれる幅では3枚だと画面1枚分を超え、下の一覧が押し出される。2枚までにする（3枚目は下の一覧にある） */
    @media (max-width: 439px) {
      .hero-pick:nth-child(n+3) { display: none; }
    }
    .trip-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 220px), 1fr)); gap: 10px; }
    .trip-card { display: grid; grid-template-columns: minmax(0, 1fr); align-content: start; gap: 2px; padding: 12px 14px; border-radius: 14px; background: #fffaf0;
      border: 1px solid #ece4d7; color: inherit; text-decoration: none; }
    .trip-card .trip-pref { color: #75685c; font-size: .75rem; }
    .trip-card .trip-name { font-weight: 850; }
    .trip-card strong { color: #6b4aa2; }
    .trip-card small { color: #62564a; font-size: .78rem; }
    .compact-list { margin: 10px 0 0; padding-left: 1.2em; display: grid; gap: 6px; }
    .compact-list span { margin-left: 8px; color: #62564a; font-size: .82rem; }
    .trip-affiliate { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px;
      margin: 24px 0; padding: 12px 14px; border: 1px solid #ece4d7; border-radius: 14px; }
    .trip-affiliate small { color: #62564a; }
    .trip-affiliate a { text-decoration: underline; }
    .related-links small { margin-left: 6px; color: #75685c; font-size: .75rem; }
    .access-list { margin: 8px 0 0; padding: 0; list-style: none; display: grid; gap: 6px; }
    .access-list strong { margin-right: 6px; white-space: nowrap; }
"""


def _planner_minutes(n):
    h, m = divmod(n, 60)
    return (f"{h}時間" if h else "") + (f"{m}分" if m else "")


def _planner_card(area, records, entry):
    route, observed = area_route(records, entry)
    mode = mode_label(area, records)
    access = area.get("access") or {}
    stops = []
    for i, r in enumerate(route, 1):
        src = pref.tile_image_url(str(r["id"]), IMAGE_DIR)
        thumb = f'<img loading="lazy" src="{escape(src)}" alt="">' if src else ""
        stops.append(f'<li>{thumb}<b>{i}</b><span>{escape(guide_stop_name(r))}</span></li>')
    actions = []
    if has_route_link(route):
        parts = muni_page._route_segments(route)
        for first, last in parts:
            url = muni_page._google_route_url(route[first:last+1])
            url += {"徒歩": "&travelmode=walking", "車": "&travelmode=driving"}.get(mode, "")
            part = f"（{first+1}〜{last+1}）" if len(parts) > 1 else ""
            actions.append(f'<a class="map" href="{escape(url)}">Google マップで経路を見る{part} ↗</a>')
    pref_name = escape(area["prefecture"])
    notes = "".join(f"<p>{escape(note)}</p>" for note in
                    (area.get("caution"), access.get("train"), access.get("note")) if note)
    return f"""<article data-pref="{pref_name}" data-mode="{escape(mode)}" data-time="{entry['p75_minutes']}">
    <div class="eyebrow">{pref_name}　／　{escape(mode)}</div>
    <h2>{escape(area['name'])}<small>{len(route)}枚</small></h2>
    <p class="time">所要時間の中央値 <strong>{_planner_minutes(entry['median_minutes'])}</strong>　75%が{_planner_minutes(entry['p75_minutes'])}以内</p>
    <p>{escape(area.get('intro', ''))}</p>
    <details><summary>{'よく巡られる順' if observed else '直線距離でのおすすめ順'}・アクセス</summary>
    <ol>{''.join(stops)}</ol>{notes}</details>
    <div class="links">{''.join(actions)}<a href="https://data.pokefuta.com{escape(trip_path(area))}">コースの詳細 →</a></div>
    </article>"""


def build_planner(ready, durations):
    items = []
    for area, records in ready:
        entry = find_entry(records, durations)
        if entry and not entry.get("measured_ids") and entry.get("p75_minutes") and entry.get("median_minutes"):
            items.append((area, records, entry))
    items.sort(key=lambda t: (-len(t[1]), t[2]["p75_minutes"]))
    template = (ROOT / "apps/web/trip_planner.html").read_text(encoding="utf-8")
    return template.replace("<!--cards-->", "\n".join(_planner_card(*item) for item in items))


def generate_all(
    records: list[dict],
    areas: list[dict],
    durations: dict,
    photos: dict[str, dict],
    slugs: dict[str, str],
    output_dir: Path,
) -> list[dict]:
    by_id = {str(r.get("id", "")): r for r in records}
    ready: list[tuple[dict, list[dict]]] = []
    for area in areas:
        rs = area_records(area, by_id)
        if rs is None:
            print(f"[generate_trip_pages] WARNING: 地点が揃っていないので出さない: {area.get('slug')}")
            continue
        ready.append((area, rs))
    # 「県/city」→（市区町村名, ページ）。city は ndjson の表記（「町田」）なので records から引く
    municipality_paths = {
        f"{m.prefecture}/{m.records[0].get('city')}": (m.name, m.path)
        for m in build_municipalities(records, slugs) if m.path and m.records
    }
    landscapes = landscape_urls(gallery.load_tagged_payload(gallery.DEFAULT_TAGGED))
    for area, rs in ready:
        out = output_dir / area["slug"]
        out.mkdir(parents=True, exist_ok=True)
        (out / "index.html").write_text(
            build_area_page(area, rs, durations, photos, ready, municipality_paths, landscapes), encoding="utf-8"
        )
    taken = {frozenset(str(r["id"]) for r in rs) for _, rs in ready}
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "index.html").write_text(
        build_index_page(ready, durations, compact_places(records, slugs, taken, durations), landscapes), encoding="utf-8"
    )
    preview = output_dir / "preview"
    preview.mkdir(exist_ok=True)
    (preview / "index.html").write_text(build_planner(ready, durations), encoding="utf-8")
    return [a for a, _ in ready]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manholes", type=Path, default=pref.DEFAULT_MANHOLES)
    parser.add_argument("--photos", type=Path, default=pref.DEFAULT_PHOTOS)
    parser.add_argument("--areas", type=Path, default=DEFAULT_TRIP_AREAS)
    parser.add_argument("--durations", type=Path, default=DEFAULT_DURATIONS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    pages = generate_all(
        load_records(args.manholes),
        load_trip_areas(args.areas),
        load_durations(args.durations, args.areas),
        load_photos(args.photos),
        load_slugs(),
        args.output,
    )
    print(f"[generate_trip_pages] wrote {len(pages)} trip pages + index to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
