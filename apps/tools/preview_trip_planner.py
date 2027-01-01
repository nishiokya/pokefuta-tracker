"""python3 -m apps.tools.preview_trip_planner output.html — offline trip picker."""
import base64
from html import escape
from pathlib import Path
import sys

from apps.scraper import generate_trip_pages as trips


def minutes(n):
    h, m = divmod(n, 60)
    return (f"{h}時間" if h else "") + (f"{m}分" if m else "")


def image(record):
    path = trips.IMAGE_DIR / f"{record['id']}_lid.jpeg"
    if not path.exists():
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode()


def card(area, records, entry):
    route, observed = trips.area_route(records, entry)
    mode = trips.mode_label(area, records)
    access = area.get("access") or {}
    stops = []
    for i, r in enumerate(route, 1):
        src = image(r)
        thumb = f'<img src="{src}" alt="">' if src else ""
        stops.append(f'<li>{thumb}<b>{i}</b><span>{escape(trips.guide_stop_name(r))}</span></li>')
    actions = []
    if trips.has_route_link(route):
        parts = trips.muni_page._route_segments(route)
        for first, last in parts:
            url = trips.muni_page._google_route_url(route[first:last+1])
            url += {"徒歩": "&travelmode=walking", "車": "&travelmode=driving"}.get(mode, "")
            part = f"（{first+1}〜{last+1}）" if len(parts) > 1 else ""
            actions.append(f'<a class="map" href="{escape(url)}">Google マップで経路を見る{part} ↗</a>')
    pref = escape(area["prefecture"])
    notes = "".join(f"<p>{escape(note)}</p>" for note in
                    (area.get("caution"), access.get("train"), access.get("note")) if note)
    return f"""<article data-pref="{pref}" data-mode="{escape(mode)}" data-time="{entry['p75_minutes']}">
    <div class="eyebrow">{pref}　／　{escape(mode)}</div>
    <h2>{escape(area['name'])}<small>{len(route)}枚</small></h2>
    <p class="time">所要時間の中央値 <strong>{minutes(entry['median_minutes'])}</strong>　75%が{minutes(entry['p75_minutes'])}以内</p>
    <p>{escape(area['intro'])}</p>
    <details><summary>{'よく巡られる順' if observed else '直線距離でのおすすめ順'}・アクセス</summary>
    <ol>{''.join(stops)}</ol>{notes}</details>
    <div class="links">{''.join(actions)}<a href="https://data.pokefuta.com{escape(trips.trip_path(area))}">コースの詳細 →</a></div>
    </article>"""


def generate():
    by_id = {str(r["id"]): r for r in trips.load_records(trips.pref.DEFAULT_MANHOLES)}
    durations = trips.load_durations()
    items = []
    for area in trips.load_trip_areas():
        records = trips.area_records(area, by_id)
        entry = trips.find_entry(records, durations) if records else None
        if entry and not entry.get("measured_ids") and entry.get("p75_minutes"):
            items.append((area, records, entry))
    items.sort(key=lambda t: (-len(t[1]), t[2]["p75_minutes"]))
    template = Path(__file__).with_name("trip_planner.html").read_text()
    return template.replace("<!--cards-->", "\n".join(card(*item) for item in items))


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(generate(), encoding="utf-8")
