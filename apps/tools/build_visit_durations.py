"""自治体のポケふたを1日で全部回った人の所要時間を、DB バックアップから集計する（手動実行）。

入力は pokefuta.com の Supabase を pg_dump した data.sql（k11 の日次バックアップ）。
public.visit の user_id / manhole_id / shot_at / is_public、public.photo の visit_id、public.manhole を読む。

出力 dataset/visit_durations.json には集計値だけを書く（人数・個人の時刻・ID は出さない）。
集計する組は自治体ごと・都道府県ごと・dataset/trip_areas.json のエリアごと。
各ページは、ここに載った manhole_ids がそのページの回れる地点と一致するときだけ
所要時間を出す（apps/scraper/visit_durations.py）。

同じファイルの next には、蓋ごとに「その蓋を撮った人が同じ日に次に撮りに行った蓋」を多い順に書く
（蓋の詳細の「次に寄れるポケふた」。docs/next-manhole-from-records.md）。公開の扱いは所要時間と同じ。

    python3 apps/tools/build_visit_durations.py --dump ~/backups/pokefuta/db/<日時>/data.sql
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import re
import struct
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "dataset" / "visit_durations.json"
DEFAULT_AREAS = ROOT / "dataset" / "trip_areas.json"
JST = timezone(timedelta(hours=9))
# 公開の記録だけで1日で全部回った人がこの人数に満たない組は出さない。よく回られる順も同じ人数で切る
MIN_PUBLIC_PEOPLE = 3
# shot_at が投稿時刻とほぼ同じ visit は、EXIF が無く投稿時刻が入っただけとみなして使わない
FALLBACK_SECONDS = 120
# next: 1枚の蓋に書く行き先の数
NEXT_MAX = 5
# ファイルの先頭に書く説明（手で書くと次の集計で消えるので、ここで書く）
COMMENT = (
    "apps/tools/build_visit_durations.py が pokefuta.com の DB バックアップから作る集計。手で編集しない（集計し直して PR にする）。"
    " 使う記録: 写真のある visit だけ。撮影時刻が投稿時刻と2分未満のもの（EXIF が無い）は使わない。日付は JST。"
    " 公開の扱い: 出すかどうかは公開の記録だけで数えて min_public_people 人以上。時間は非公開の記録も含めて計算する。人数は書かない。"
    " entries: 地点の組（自治体・都道府県・trip_areas.json のエリア）を1日で全部回った人の、1枚目から最後の1枚までの時間"
    "（p25/median/p75 分）と、よく回られる順（common_order）。回った人が多い順に並ぶ。"
    " next: 蓋の id → その蓋を撮った人が同じ日に次に撮った別の蓋を、公開の記録の人数が多い順（同数は直線距離の近い順）に最大5件。"
    "median_minutes はその蓋を撮ってから次の蓋を撮るまでの時間の中央値（移動だけでなく寄り道・食事も入る）。蓋の詳細の「次に寄れるポケふた」が読む。"
)


def read_copy(dump: Path, table: str) -> list[dict[str, str]]:
    header = f'COPY "public"."{table}" '
    rows: list[dict[str, str]] = []
    cols: list[str] | None = None
    with dump.open(encoding="utf-8") as f:
        for line in f:
            if cols is None:
                if line.startswith(header):
                    cols = [c.strip(' "') for c in line.split("(", 1)[1].split(")")[0].split(",")]
                continue
            if line.startswith("\\."):
                break
            rows.append(dict(zip(cols, line.rstrip("\n").split("\t"))))
    if cols is None:
        raise SystemExit(f"{dump} に public.{table} がない")
    return rows


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("+00", "+00:00")).astimezone(JST)


def quartile(values: list[float], p: float) -> float:
    v = sorted(values)
    i = (len(v) - 1) * p
    lo = int(i)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (i - lo)


def manhole_groups(manholes: list[dict[str, str]], areas: list[dict] | None = None) -> dict[frozenset[str], str]:
    """集計する地点の組 → 表示名。自治体ごと・都道府県ごと・手で登録したエリア（trip）ごと。

    同じ組が2回出たら先の名前を使う（県の全部が1自治体にあるときは自治体名）。
    """
    by_key: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    for r in manholes:
        if r.get("is_active") == "t":
            by_key[(r["prefecture"], r["municipality"])].add(r["id"])
            by_key[(r["prefecture"], "")].add(r["id"])
    groups: dict[frozenset[str], str] = {}
    for (prefecture, municipality), ids in sorted(by_key.items(), key=lambda kv: kv[0][1] == ""):
        groups.setdefault(frozenset(ids), f"{prefecture}{municipality}")
    for area in areas or []:
        groups.setdefault(frozenset(str(i) for i in area["manhole_ids"]), area.get("name", ""))
        # duration（任意）: ページに出す一部の地点の組（apps/scraper/visit_durations.py apply_partial_durations）
        if area.get("duration"):
            groups.setdefault(
                frozenset(str(i) for i in area["duration"]["manhole_ids"]),
                f"{area.get('name', '')}（{area['duration']['label']}）",
            )
    return {ids: label for ids, label in groups.items() if len(ids) >= 2}


Days = dict[tuple[str, object], dict[str, datetime]]


def shots_by_day(
    manholes: list[dict[str, str]],
    visits: list[dict[str, str]],
    photo_visit_ids: set[str] | None = None,
) -> tuple[Days, Days]:
    """ユーザー × JST の日付ごとに、各マンホールを最初に撮った時刻（全部と、公開だけ）。"""
    active = {r["id"] for r in manholes if r.get("is_active") == "t"}
    days_all: Days = collections.defaultdict(dict)
    days_public: Days = collections.defaultdict(dict)
    for v in visits:
        if v["shot_at"] == "\\N" or v["manhole_id"] not in active:
            continue
        if photo_visit_ids is not None and v["id"] not in photo_visit_ids:
            continue
        shot = _time(v["shot_at"])
        if abs((shot - _time(v["created_at"])).total_seconds()) < FALLBACK_SECONDS:
            continue
        targets = [days_all] + ([days_public] if v.get("is_public") == "t" else [])
        for days in targets:
            day = days[(v["user_id"], shot.date())]
            if v["manhole_id"] not in day or shot < day[v["manhole_id"]]:
                day[v["manhole_id"]] = shot
    return days_all, days_public


def manhole_points(manholes: list[dict[str, str]]) -> dict[str, tuple[float, float]]:
    """manhole.location（PostGIS の EWKB の16進）→ (緯度, 経度)。読めないものは入れない。"""
    points: dict[str, tuple[float, float]] = {}
    for r in manholes:
        raw = r.get("location") or ""
        try:
            data = bytes.fromhex(raw)
        except ValueError:
            continue
        if len(data) < 21 or data[0] != 1:  # リトルエンディアンだけ（pg_dump の出力）
            continue
        (geom_type,) = struct.unpack("<I", data[1:5])
        offset = 9 if geom_type & 0x20000000 else 5  # SRID つきなら4バイト飛ばす
        if geom_type & 0xFF != 1 or len(data) < offset + 16:
            continue
        lng, lat = struct.unpack("<dd", data[offset:offset + 16])
        points[r["id"]] = (lat, lng)
    return points


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def build_next(
    manholes: list[dict[str, str]],
    visits: list[dict[str, str]],
    photo_visit_ids: set[str] | None = None,
) -> dict[str, list[dict]]:
    """蓋ごとに、その蓋を撮った人が同じ日に次に撮った別の蓋（next）。

    - 「次」: その人のその日の記録を、各蓋を最初に撮った時刻で並べて、すぐ次の蓋。A→B と B→A は別に数える
    - 出すかどうか: その組（A の次に B）を、A も B も公開の記録で撮った人が MIN_PUBLIC_PEOPLE 人以上
      （隣り合うかは非公開も含めた全記録で決める。間に非公開の蓋を挟んだ A→B は、本当の「次」ではないので数えない。
      さらに公開の記録だけでも A が B より先に撮られていること。非公開で A→公開で B→公開で A を撮り直した日は、
      公開の記録は B→A なので A→B には数えない）
    - 並び: 公開の記録の人数が多い順。同数は直線距離の近い順、その次は id
    - median_minutes: 非公開の記録も含めた全員の、A を撮ってから B を撮るまでの時間の中央値。1人1回（最初の日）
    - 人数は出力しない
    """
    days_all, days_public = shots_by_day(manholes, visits, photo_visit_ids)
    public_people: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    minutes: dict[tuple[str, str], dict[str, tuple[object, float]]] = collections.defaultdict(dict)
    for (user, date), shots in days_all.items():
        public = days_public.get((user, date), {})
        seq = sorted(shots, key=lambda m: shots[m])
        for a, b in zip(seq, seq[1:]):
            pair = (a, b)
            if a in public and b in public and public[a] < public[b]:
                public_people[pair].add(user)
            gap = (shots[b] - shots[a]).total_seconds() / 60
            if user not in minutes[pair] or date < minutes[pair][user][0]:
                minutes[pair][user] = (date, gap)

    points = manhole_points(manholes)

    def distance(a: str, b: str) -> float:
        return _km(points[a], points[b]) if a in points and b in points else math.inf

    ranked: dict[str, list[tuple[int, float, str]]] = collections.defaultdict(list)
    for (a, b), people in public_people.items():
        if len(people) >= MIN_PUBLIC_PEOPLE:
            ranked[a].append((-len(people), distance(a, b), b))
    out: dict[str, list[dict]] = {}
    for a in sorted(ranked, key=int):
        out[a] = [
            {"id": b, "median_minutes": round(quartile([m for _, m in minutes[(a, b)].values()], 0.5))}
            for _, _, b in sorted(ranked[a], key=lambda t: (t[0], t[1], int(t[2])))[:NEXT_MAX]
        ]
    return out


def build(
    manholes: list[dict[str, str]],
    visits: list[dict[str, str]],
    areas: list[dict] | None = None,
    photo_visit_ids: set[str] | None = None,
) -> list[dict]:
    """photo_visit_ids は写真のある visit の id（写真の無い visit は撮影時刻の出どころが不確かなので使わない）。

    - 出すかどうか: 公開の記録だけで、その組を1日で全部回った人が MIN_PUBLIC_PEOPLE 人以上
    - 所要時間の幅: 非公開の記録も含めた全員で計算する（プライバシーポリシー「3. 公開される情報」）
    - よく回られる順: 公開の記録の人だけで、MIN_PUBLIC_PEOPLE 人以上が同じ道筋のとき
    - 人数は出力しない
    """
    groups = manhole_groups(manholes, areas)
    days_all, days_public = shots_by_day(manholes, visits, photo_visit_ids)

    def completions(days, ids) -> dict[str, tuple[object, float, tuple[str, ...]]]:
        # その組を同じ日に全部撮った人の、組の1枚目→最後の1枚の時間と順番。1人1回（最初の日）。
        per_user: dict[str, tuple[object, float, tuple[str, ...]]] = {}
        for (user, date), shots in days.items():
            if not ids <= shots.keys():
                continue
            seq = sorted(ids, key=lambda m: shots[m])
            minutes = (shots[seq[-1]] - shots[seq[0]]).total_seconds() / 60
            if user not in per_user or date < per_user[user][0]:
                per_user[user] = (date, minutes, tuple(seq))
        return per_user

    ranked = []
    for ids, label in groups.items():
        public = completions(days_public, ids)
        if len(public) < MIN_PUBLIC_PEOPLE:
            continue
        everyone = completions(days_all, ids)
        minutes = [m for _, m, _ in everyone.values()]
        entry = {
            "label": label,
            "manhole_ids": sorted(ids, key=int),
            "p25_minutes": round(quartile(minutes, 0.25)),
            "p75_minutes": round(quartile(minutes, 0.75)),
            "median_minutes": round(quartile(minutes, 0.5)),
        }
        # 往路と復路は同じ道筋として数える
        orders = collections.Counter(min(o, o[::-1]) for _, _, o in public.values())
        (order, n), = orders.most_common(1)
        if n >= MIN_PUBLIC_PEOPLE:
            entry["common_order"] = list(order)
        ranked.append((len(everyone), entry))
    # 回った人が多い順に並べる（人数そのものは書かない）
    return [entry for _, entry in sorted(ranked, key=lambda t: (-t[0], t[1]["label"]))]


def measured_on_from_path(dump: Path) -> str | None:
    """バックアップの日時ディレクトリ（…/2026-10-11T0416+0900/data.sql）から日付を取る。実行日は使わない。"""
    for part in reversed(dump.resolve().parts):
        match = re.match(r"(\d{4}-\d{2}-\d{2})T", part)
        if match:
            return match.group(1)
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--areas", type=Path, default=DEFAULT_AREAS)
    parser.add_argument(
        "--measured-on",
        help="ページに出す集計日（YYYY-MM-DD）。省略時はバックアップのディレクトリ名（2026-10-11T0416+0900）から取る",
    )
    args = parser.parse_args()
    measured_on = args.measured_on or measured_on_from_path(args.dump)
    if not measured_on:
        raise SystemExit("集計日が分からない。--measured-on YYYY-MM-DD を渡す")
    areas = json.loads(args.areas.read_text(encoding="utf-8"))["areas"] if args.areas.exists() else []
    photo_visit_ids = {p["visit_id"] for p in read_copy(args.dump, "photo")}
    manholes = read_copy(args.dump, "manhole")
    visits = read_copy(args.dump, "visit")
    entries = build(manholes, visits, areas, photo_visit_ids)
    next_stops = build_next(manholes, visits, photo_visit_ids)
    payload = {
        "_comment": COMMENT,
        "measured_on": measured_on,
        "min_public_people": MIN_PUBLIC_PEOPLE,
        "entries": entries,
        "next": next_stops,
    }
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[build_visit_durations] {len(entries)} 組・次の蓋 {len(next_stops)} 枚分 → {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
