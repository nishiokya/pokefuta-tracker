"""ポケモン公園（dataset/pokemon_park.tsv）の読み込み。

ポケモン公園は「ポケモンローカルActs」の推しポケモンの遊具がある公園で、どの公園にも開園記念の
ポケふたが園内に1枚ある。TSV は手で更新し、manhole_id にその蓋の番号を書く
（公園の座標は代表点。蓋との対応は距離で推さず、番号で持つ）。

使う所:
- マンホール詳細ページの「ポケモン公園の中にあるポケふた」の欄と札（generate_manhole_pages.py）
- 特集 /features/pokemon-parks/（dataset/features/pokemon-parks.json。公園を足したら特集にも足す）
- 県ページの「◯◯県のポケモン公園」の欄（generate_prefecture_pages.py）
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PARKS = ROOT / "dataset" / "pokemon_park.tsv"
FEATURE_PATH = "/features/pokemon-parks/"
_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def load_parks(path: Path = DEFAULT_PARKS) -> list[dict]:
    """開園済みで蓋の番号がある公園。ファイルが無いときは空。"""
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    return [
        {k: (v or "").strip() for k, v in row.items()}
        for row in rows
        if (row.get("id") or "").strip()
        and (row.get("status") or "").strip() == "open"
        and (row.get("manhole_id") or "").strip()
    ]


def parks_by_manhole(parks: list[dict]) -> dict[str, dict]:
    return {p["manhole_id"]: p for p in parks}


def open_date_label(park: dict) -> str:
    """「2021-12-12」→「2021年12月12日」。形が違うときは空。"""
    m = _DATE_RE.match(park.get("open_date", ""))
    return f"{m.group(1)}年{int(m.group(2))}月{int(m.group(3))}日" if m else ""


def host_place(park: dict) -> str:
    """公園がある場所（「道の駅なみえ」など）。note の「（代表点）」「。座標は…」は除く。"""
    note = park.get("note", "")
    note = re.split(r"[。（(]", note, maxsplit=1)[0]
    return note.strip()


def is_official_url(url: str) -> bool:
    return url.startswith("https://")
