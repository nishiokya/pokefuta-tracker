"""「1日で回るのにかかる時間」の文（都道府県ページ・市区町村ページ・/trip/ で共有）。

dataset/visit_durations.json は apps/tools/build_visit_durations.py が DB バックアップから作る集計。
載っている manhole_ids がページの回れる地点とぴったり一致するときだけ出す
（蓋が増えた・設置予定が設置されたなど、集計後に地点が変わった自治体では黙って消える）。
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DURATIONS = ROOT / "dataset" / "visit_durations.json"
DEFAULT_TRIP_AREAS = ROOT / "dataset" / "trip_areas.json"
TRIP_BASE = "/trip/"
# 移動手段の目安。地点の端から端まで（いちばん離れた2地点の間）の直線距離で決める
WALK_MAX_KM = 2.5
BUS_OR_BIKE_MAX_KM = 6.0
MODE_LABELS = {"walk": "徒歩", "bus": "バス・自転車", "car": "車"}


def load_trip_areas(path: Path = DEFAULT_TRIP_AREAS) -> list[dict]:
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("areas", [])


def trip_path(area: dict) -> str:
    return f"{TRIP_BASE}{area['slug']}/"


def load_durations(path: Path = DEFAULT_DURATIONS, areas_path: Path = DEFAULT_TRIP_AREAS) -> dict:
    """集計（visit_durations.json）に、同じ地点の組の /trip/ ページの URL を添えて返す。"""
    if not path.exists():
        return {}
    durations = json.loads(path.read_text(encoding="utf-8"))
    areas = load_trip_areas(areas_path)
    durations["trip_paths"] = {
        ",".join(sorted(str(i) for i in area["manhole_ids"])): trip_path(area)
        for area in areas
    }
    durations["entries"] = apply_partial_durations(durations.get("entries", []), areas)
    return durations


def load_next_stops(path: Path = DEFAULT_DURATIONS) -> dict:
    """蓋の詳細の「次に寄れるポケふた」: {"measured_on": 集計日, "next": {蓋の id: [{id, median_minutes}, ...]}}。

    集計が無い・next が無いときは next が空で、詳細ページは今までどおり直線距離の近い順を出す。
    """
    if not path.exists():
        return {"measured_on": "", "next": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"measured_on": str(data.get("measured_on", "")), "next": data.get("next") or {}}


def _ids_key(ids) -> str:
    return ",".join(sorted(str(i) for i in ids))


def apply_partial_durations(entries: list[dict], areas: list[dict]) -> list[dict]:
    """trip_areas.json の duration（任意）: 全部を1日で回る時間が目安にならないエリアは、一部の地点の時間を出す。

    例: 宇治は館内の1枚が入館の予約時刻しだいなので、宇治川沿いの2か所の時間を出す。
    エリアの全地点の組の集計は、一部の地点の集計（measured_ids・measured_label つき）に置き換える。
    並び（回った人が多い順）も、出す時間と同じ一部の地点の集計の位置にそろえる。
    一部の地点の集計が無ければ、エリアの全地点の時間も出さない（予約待ちの時間を目安に見せないため）。
    """
    out = list(entries)
    for area in areas:
        partial = area.get("duration")
        if not partial:
            continue
        full_key, part_key = _ids_key(area["manhole_ids"]), _ids_key(partial["manhole_ids"])
        index = next((i for i, e in enumerate(out) if _ids_key(e["manhole_ids"]) == full_key), None)
        source = next((e for e in entries if _ids_key(e["manhole_ids"]) == part_key), None)
        if source is None:
            if index is not None:
                out.pop(index)
            continue
        if index is not None:
            out.pop(index)
        alias = {
            **{k: v for k, v in source.items() if k != "common_order"},
            "manhole_ids": sorted((str(i) for i in area["manhole_ids"]), key=lambda x: (len(x), x)),
            "measured_ids": sorted(str(i) for i in partial["manhole_ids"]),
            "measured_label": partial["label"],
        }
        out.insert(out.index(source), alias)
    return out


def entry_range(entry: dict) -> str:
    """一覧に出す時間の目安。一部の地点の時間なら、どこの時間かを添える（「約10〜25分（宇治川沿いの2か所）」）。"""
    text = duration_range(entry["p25_minutes"], entry["p75_minutes"])
    return f"{text}（{entry['measured_label']}）" if entry.get("measured_label") else text


def _visitable(records: list[dict]) -> list[dict]:
    return [
        record for record in records
        if record.get("installed") is not False
        and record.get("status", "active") == "active"
        and isinstance(record.get("lat"), (int, float))
        and isinstance(record.get("lng"), (int, float))
    ]


def _distance_km(a: dict, b: dict) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (a["lat"], a["lng"], b["lat"], b["lng"]))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    )
    return 2 * 6371 * math.asin(math.sqrt(h))


def farthest_gap_km(records: list[dict]) -> float:
    """ほかの地点からいちばん離れた地点の、最寄りの地点までの直線距離。"""
    points = _visitable(records)
    if len(points) < 2:
        return 0.0
    return max(
        min(_distance_km(p, q) for q in points if q is not p)
        for p in points
    )


def spread_km(records: list[dict]) -> float:
    """端から端まで: いちばん離れた2地点の間の直線距離。"""
    points = _visitable(records)
    return max(
        (_distance_km(a, b) for i, a in enumerate(points) for b in points[i + 1:]),
        default=0.0,
    )


def travel_mode(records: list[dict]) -> str:
    km = spread_km(records)
    if km < WALK_MAX_KM:
        return "walk"
    return "bus" if km <= BUS_OR_BIKE_MAX_KM else "car"


def mode_label(area: dict, records: list[dict]) -> str:
    """一覧に出す移動の目安。船に乗るなど距離だけでは決まらないエリアは trip_areas.json の mode_label で上書きする。"""
    return area.get("mode_label") or MODE_LABELS[travel_mode(records)]


def _km_label(km: float) -> str:
    meters = max(100, round(km * 1000, -2))
    if meters < 1000:
        return f"約{meters:.0f}m"
    return f"約{km:.1f}km" if km < 10 else f"約{km:.0f}km"


def format_minutes(minutes: float) -> str:
    """1時間未満は5分単位、1時間以上は10分単位。30分は「半」。"""
    if minutes < 60:
        return f"{max(5, round(minutes / 5) * 5)}分"
    rounded = round(minutes / 10) * 10
    hours, rest = divmod(rounded, 60)
    if rest == 0:
        return f"{hours}時間"
    if rest == 30:
        return f"{hours}時間半"
    return f"{hours}時間{rest}分"


def duration_span(low: float, high: float) -> str:
    """「1時間20分〜2時間半」。両端が同じに丸まったら1つ（「25分」）。"""
    a, b = format_minutes(low), format_minutes(high)
    return a if a == b else f"{a}〜{b}"


def duration_range(low: float, high: float) -> str:
    return f"約{duration_span(low, high)}"


def find_entry(records: list[dict], durations: dict) -> dict | None:
    ids = {str(record.get("id", "")) for record in _visitable(records)}
    if len(ids) < 2:
        return None
    for entry in durations.get("entries", []):
        if set(entry.get("manhole_ids", [])) == ids:
            return entry
    return None


MODE_RANK = {"walk": 0, "bus": 1, "car": 2}


def recommended_order(areas: list[tuple[dict, list[dict]]], durations: dict) -> list[tuple[dict, list[dict]]]:
    """所要時間の目安があるエリアを、徒歩 → バス・自転車 → 車、同じ移動手段では回った人が多い順に並べる。

    /trip/ の一覧・ヒーローと、トップの「1日で回るルート」は同じこの順を使う（おすすめを揃える、2026-12-29）。
    visit_durations.json の entries は回った人が多い順に並んでいる（人数そのものは書かない）。
    """
    rank = {",".join(e["manhole_ids"]): i for i, e in enumerate(durations.get("entries", []))}
    measured = [(a, rs, find_entry(rs, durations)) for a, rs in areas]
    measured = [(a, rs, e) for a, rs, e in measured if e]
    measured.sort(key=lambda t: (MODE_RANK[travel_mode(t[1])], rank.get(",".join(t[2]["manhole_ids"]), len(rank))))
    return [(a, rs) for a, rs, _ in measured]


def recommended_picks(areas: list[tuple[dict, list[dict]]], durations: dict, limit: int) -> list[tuple[dict, list[dict]]]:
    """おすすめの先頭 limit 件。車中心のエリアは一覧にだけ残し、おすすめには入れない。"""
    return [(a, rs) for a, rs in recommended_order(areas, durations) if travel_mode(rs) != "car"][:limit]


def mode_hint(records: list[dict]) -> str:
    km = _km_label(spread_km(records))
    mode = travel_mode(records)
    if mode == "walk":
        return f"いちばん遠い2か所でも直線で{km}なので、歩いて回れます。"
    if mode == "bus":
        return f"いちばん遠い2か所は直線で{km}離れているので、バスや自転車があると楽です。"
    return f"いちばん遠い2か所は直線で{km}離れているので、車があると回りやすいです。"


def duration_text(records: list[dict], durations: dict) -> str:
    entry = find_entry(records, durations)
    if not entry:
        return ""
    if entry.get("measured_label"):
        measured = [r for r in records if str(r.get("id", "")) in set(entry["measured_ids"])]
        return (
            f"{entry['measured_label']}を回った人は、たいてい"
            f"{duration_span(entry['p25_minutes'], entry['p75_minutes'])}ほどかかっています。"
            + mode_hint(measured)
        )
    count = len(entry["manhole_ids"])
    return (
        f"{count}か所を1日で回った人は、たいてい"
        f"{duration_span(entry['p25_minutes'], entry['p75_minutes'])}ほどかかっています。"
        + mode_hint(records)
    )


def _date_label(value: str) -> str:
    try:
        y, m, d = (int(x) for x in value.split("-"))
    except ValueError:
        return value
    return f"{y}年{m}月{d}日"


def duration_note(durations: dict) -> str:
    # 「たいてい」の幅は、かかった時間の短い順に並べて25%〜75%（とても速い人・とてもゆっくりな人を除いた範囲）
    measured_on = _date_label(str(durations.get("measured_on", "")))
    return (
        '<p class="visit-duration-note">ポケふた写真館に投稿された写真の撮影時刻から計算しました。'
        '最初の1枚を撮ってから最後の1枚を撮るまでの時間で、1か所目に着くまでの移動は入りません。'
        'とても速い人と、とてもゆっくりな人を除いた範囲です'
        f'（{escape(measured_on)}時点）。</p>'
    )


def duration_html(records: list[dict], durations: dict) -> str:
    text = duration_text(records, durations)
    if not text:
        return ""
    ids = ",".join(sorted(str(r.get("id", "")) for r in _visitable(records)))
    path = durations.get("trip_paths", {}).get(ids, "")
    link = (
        f' <a class="inline-link" href="{escape(path)}" data-track="trip_link_click" '
        'data-surface="visit_duration" data-destination="trip">回り方を詳しく見る</a>'
        if path else ""
    )
    return (
        f'<p class="visit-duration">{escape(text)}{link}</p>'
        + duration_note(durations)
    )
