#!/usr/bin/env python3
"""gmanhole_map.html にガンダムマンホールの都道府県別一覧を静的に差し込んで dist へ書き出す。

地図は Leaflet で描くので、元の HTML には設置場所の本文が無い。「ガンダムマンホール 一覧 地図」
などの検索はこのページが受けている（作品ガイド /characters/gundam/ より表示・順位とも上）ため、
一覧をこのページの本文として持たせる。テンプレートは apps/web/gmanhole_map.html で、
マーカーの位置にだけ差し込む（件数 <!-- GUNDAM_SUMMARY --> は何か所でも、一覧 <!-- GUNDAM_LIST --> は1か所）。
「対象作品」の一覧（<!-- WORK_LIST -->）と構造化データ（"<!-- WORK_ITEMS -->"）も、
作品が増えたときに手で直さなくて済むよう character_manholes.ndjson から作る。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from html import escape
from pathlib import Path
from urllib.parse import quote

try:
    from apps.scraper.generate_character_manhole_page import ROOT, _is_active, load_ndjson
    from apps.scraper.character_manhole_works import GUNDAM_WORK_NAME
    from apps.scraper.generate_character_work_pages import json_script, safe_url
    from apps.scraper.prefectures import PREFECTURE_ORDER
except ModuleNotFoundError as exc:
    if exc.name != "apps":
        raise
    from generate_character_manhole_page import ROOT, _is_active, load_ndjson
    from character_manhole_works import GUNDAM_WORK_NAME
    from generate_character_work_pages import json_script, safe_url
    from prefectures import PREFECTURE_ORDER

DEFAULT_TEMPLATE = ROOT / "apps/web/gmanhole_map.html"
DEFAULT_GUNDAM = ROOT / "docs/gmanhole.ndjson"
DEFAULT_CHARACTERS = ROOT / "docs/character_manholes.ndjson"
SUMMARY_MARKER = "<!-- GUNDAM_SUMMARY -->"
LIST_MARKER = "<!-- GUNDAM_LIST -->"
WORK_LIST_MARKER = "<!-- WORK_LIST -->"
WORK_ITEMS_MARKER = '"<!-- WORK_ITEMS -->"'  # JSON の文字列ごと配列に置き換える


def gundam_records(records: list[dict]) -> list[dict]:
    """掲載中で都道府県が分かるものだけ。取り込みに失敗した行（status=invalid）は出さない。"""
    order = {pref: i for i, pref in enumerate(PREFECTURE_ORDER)}
    selected = [r for r in records if _is_active(r) and r.get("prefecture")]
    return sorted(selected, key=lambda r: (order.get(r["prefecture"], 999), str(r.get("city") or ""), str(r.get("id"))))


def summary_html(records: list[dict]) -> str:
    prefs = {r["prefecture"] for r in records}
    return f"{len(records)}基・{len(prefs)}都道府県"


def list_html(records: list[dict]) -> str:
    groups: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        groups[record["prefecture"]].append(record)
    sections = []
    for pref, rows in groups.items():
        items = []
        for r in rows:
            name = escape(str(r.get("title") or "ガンダムマンホール"))
            # 住所は市町村から始まるので、市町村名を前に重ねない。住所が無い行だけ市町村を出す
            place = escape(str(r.get("address") or r.get("city") or ""))
            source = safe_url(r.get("detail_url"))
            link = (f' <a href="{escape(source)}" target="_blank" rel="noopener noreferrer">出典 ↗</a>'
                    if source else "")
            # 座標が無い行は地図にピンが無いので、ボタンも出さない
            on_map = (f'<button type="button" class="gundam-map-btn" data-gundam-id="{escape(str(r.get("id")))}" '
                      f'aria-label="{name}を地図で見る">地図で見る</button>'
                      if r.get("lat") is not None and r.get("lng") is not None else "")
            items.append(f'<li id="gundam-{quote(str(r.get("id")), safe="")}"><strong>{name}</strong>'
                         f'{link}{on_map}<span>{place}</span></li>')
        sections.append(f'<details class="gundam-pref"><summary>{escape(pref)} <small>{len(rows)}基</small></summary>'
                        f'<ul>{"".join(items)}</ul></details>')
    return (f'<section id="gundam-list" class="gundam-list" aria-labelledby="gundam-list-heading">'
            f'<h2 id="gundam-list-heading">ガンダムマンホール一覧（都道府県別・{summary_html(records)}）</h2>'
            '<p>都道府県を開くと、設置場所の名前・住所と出典（ガンダムマンホール公式サイト）を確認でき、地図の位置も開けます。'
            '移設・撤去や施設の開放時間は、訪問前に出典でご確認ください。'
            '回り方や作品の解説は<a href="./characters/gundam/">ガンダムマンホールのガイド</a>にまとめています。</p>'
            f'{"".join(sections)}</section>')


def work_groups(records: list[dict]) -> list[tuple[str, list[dict]]]:
    """掲載中のキャラクターマンホールを作品ごとに、枚数の多い順（同数はデータの順）で返す。"""
    groups: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        if _is_active(record) and record.get("work"):
            groups[record["work"]].append(record)
    return sorted(groups.items(), key=lambda pair: -len(pair[1]))


def place_label(records: list[dict]) -> str:
    """1県なら2市町村まで名前を添え、3県までは県名、それより多ければ県の数。"""
    found = {r["prefecture"] for r in records if r.get("prefecture")}
    prefs = [p for p in PREFECTURE_ORDER if p in found]
    if len(prefs) > 3:
        return f"{len(prefs)}都道府県"
    if len(prefs) != 1:
        return "・".join(prefs)
    # 政令市の区は市にまとめる（静岡市葵区・清水区 → 静岡市）
    cities = list(dict.fromkeys(re.sub(r"(市).+区$", r"\1", r["city"]) for r in records if r.get("city")))
    return prefs[0] + ("・".join(cities) if len(cities) <= 2 else "")


def work_list_html(groups: list[tuple[str, list[dict]]]) -> str:
    items = []
    for work, rows in groups:
        place = place_label(rows)
        items.append(f"<li>{escape(work)} — {len(rows)}枚{f'（{escape(place)}）' if place else ''}</li>")
    return "\n      ".join(items)


def work_items_json(groups: list[tuple[str, list[dict]]]) -> str:
    names = [GUNDAM_WORK_NAME, *(work for work, _ in groups), "ポケットモンスター（ポケふた）"]
    items = [{"@type": "ListItem", "position": i, "name": name} for i, name in enumerate(names, 1)]
    return json_script(items)


def render(template: str, records: list[dict], characters: list[dict]) -> str:
    if not records:
        raise ValueError("No active Gundam manholes with a prefecture")
    if template.count(LIST_MARKER) != 1:
        raise ValueError(f"{LIST_MARKER} must appear exactly once in the template")
    if SUMMARY_MARKER not in template:
        raise ValueError(f"{SUMMARY_MARKER} is missing from the template")
    for marker in (WORK_LIST_MARKER, WORK_ITEMS_MARKER):
        if template.count(marker) != 1:
            raise ValueError(f"{marker} must appear exactly once in the template")
    groups = work_groups(characters)
    if not groups:
        raise ValueError("No active character manholes")
    return (template.replace(SUMMARY_MARKER, summary_html(records))
            .replace(WORK_LIST_MARKER, work_list_html(groups))
            .replace(WORK_ITEMS_MARKER, work_items_json(groups))
            .replace(LIST_MARKER, list_html(records)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE)
    parser.add_argument("--gundam", type=Path, default=DEFAULT_GUNDAM)
    parser.add_argument("--characters", type=Path, default=DEFAULT_CHARACTERS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    records = gundam_records(load_ndjson(args.gundam))
    html = render(args.template.read_text(encoding="utf-8"), records, load_ndjson(args.characters))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(html, encoding="utf-8")
    print(f"Wrote {args.output} ({summary_html(records)})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
