#!/usr/bin/env python3
"""Convert pokefuta.ndjson into a KML snapshot."""

import argparse
import json
import sys
from pathlib import Path
from html import escape
from typing import Any, Dict, List, Optional
from urllib.parse import quote
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).parent))
from site_terms import term  # noqa: E402
from manhole_tile_image import tile_image_url  # noqa: E402
from display_names import landmark_label, municipality_label  # noqa: E402
from manhole_records import google_maps_url, load_photos  # noqa: E402
from photo_caption import format_display_name, format_photo_date  # noqa: E402
from generate_pokemon_pages import _normalize_katakana  # noqa: E402
from generate_pokemon_pages import load_pokemon_metadata as _load_pokemon_metadata_with_forms  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
IMAGE_DIR = ROOT / "dataset" / "manhole" / "image"
SITE_URL = "https://data.pokefuta.com/"
ICON_BASE_URL = SITE_URL + "manhole/kml-icons/"
COMMENT_MAX_CHARS = 100

KML_NS = "http://www.opengis.net/kml/2.2"
ET.register_namespace("", KML_NS)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        default="apps/scraper/pokefuta.ndjson",
        help="Path to the source NDJSON file",
    )
    parser.add_argument(
        "--output",
        default="docs/pokefuta.kml",
        help="Path where the generated KML will be written",
    )
    parser.add_argument(
        "--icon-output-dir", type=Path,
        help="Generate circular PNG icons here (used by the Pages build)",
    )
    # 吹き出しの写真は、いま公開されている代表写真（このファイルに ID がある蓋）だけに出す。
    # 非公開にされても {id}_latest.jpeg は消えずに残るので、ファイルの有無だけでは決めない
    parser.add_argument(
        "--photos", type=Path, default=ROOT / "docs" / "latest-manhole-photos.json",
        help="Currently public representative photos; only these get a balloon photo",
    )
    # 撮影者名・ひとことは利用者の情報なので、コミットされる docs/pokefuta.kml には入れない。
    # 付けるのは公開用の配布物を作る pages-deploy.yml だけ（AGENTS.md の公開範囲の決まり）
    parser.add_argument(
        "--photo-credit", action="store_true",
        help="Include the photographer name and comment (deploy output only)",
    )
    parser.add_argument(
        "--pokemon-metadata", type=Path, default=ROOT / "docs" / "pokemon_metadata.json",
        help="Pokémon names/types shown in the balloon",
    )
    parser.add_argument(
        "--include-deleted",
        action="store_true",
        help="Include records whose status is not active",
    )
    parser.add_argument(
        "--document-name",
        default=term("en"),
        help="<Document><name> value for the KML output",
    )
    return parser.parse_args()


def _safe_float(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _load_records(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"NDJSON file not found: {path}")
    records: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            records.append(obj)
    return records


def _format_name(record: Dict[str, Any]) -> str:
    # place_label は title が自治体単位で重複するレコードにだけ入る場所名
    # （例: 指宿市 砂むし会館砂楽）。KML はポケモン名を別枠で見せられないので、
    # 下でどちらにせよポケモン名を添える
    title = (record.get("place_label") or record.get("title") or "").strip()
    fallback = f"{term('en', 1)} #{record.get('id', '?')}"
    pokemons = record.get("pokemons") or []
    if isinstance(pokemons, list) and pokemons:
        pokemon_summary = ", ".join(str(p) for p in pokemons if p)
        if pokemon_summary:
            return f"{title or fallback} ({pokemon_summary})"
    return title or fallback


def load_pokemon_metadata(path: Path) -> Dict[str, Dict[str, Any]]:
    """詳細ページと同じ読み方（アローラロコンなど地域名付きの名前も引ける）。読めなければ空。"""
    try:
        return _load_pokemon_metadata_with_forms(path)
    except (OSError, ValueError):
        return {}


def _pokemon_line(name: str, meta: Dict[str, Dict[str, Any]]) -> str:
    row = meta.get(name) or meta.get(_normalize_katakana(name)) or {}
    en = (row.get("names") or {}).get("en", "")
    types = "・".join(t.get("ja", "") for t in row.get("types") or [] if isinstance(t, dict) and t.get("ja"))
    extra = " / ".join(x for x in (en, f"タイプ: {types}" if types else "",
                                   f"第{row['generation']}世代" if row.get("generation") else "") if x)
    head = f"<b>{escape(name)}</b>"
    return head + (f" <small>({escape(extra)})</small>" if extra else "")


def _row(label: str, value: str) -> str:
    return f"<tr><td valign='top' nowrap>{escape(label)}</td><td>{value}</td></tr>"


def _link(href: str, label: str) -> str:
    return f"<a href='{escape(href, quote=True)}'>{escape(label)}</a>"


def _format_rich_description(record: Dict[str, Any], *, photo_url: str = "",
                             photo: Optional[Dict[str, Any]] = None,
                             pokemon_meta: Optional[Dict[str, Dict[str, Any]]] = None) -> str:
    """吹き出しの HTML。図鑑の詳細ページ（/manholes/{id}/）のヒーローと「設置場所」欄に合わせる。

    KML はサイトの外（Google マイマップ・Google Earth）で開くので、CSS に頼らず素の HTML で書き、
    画像とリンクは絶対 URL にする。500 件分が1ファイルに入るので、インラインの style は付けない。
    """
    mid = str(record.get("id", "")).strip()
    pokemons = [str(p) for p in record.get("pokemons") or [] if p]
    prefecture = str(record.get("prefecture") or "")
    city = str(record.get("city") or "")
    parts: List[str] = ["<div style='max-width:320px'>"]

    if photo_url:
        parts.append(f"<img src='{escape(photo_url, quote=True)}' width='300' alt=''>")
        credit = []
        if photo:
            name = format_display_name(photo.get("display_name"))
            if name:
                credit.append(f"写真: {name}")
            shot = format_photo_date(photo.get("shot_at") or photo.get("created_at"), "ja", with_year=True)
            if shot:
                credit.append(shot)
        if credit:
            parts.append(f"<br><small>{escape(' · '.join(credit))}</small>")
        comment = " ".join(str((photo or {}).get("comment") or "").split())
        if comment:
            if len(comment) > COMMENT_MAX_CHARS:
                comment = comment[:COMMENT_MAX_CHARS - 3] + "…"
            parts.append(f"<p>「{escape(comment)}」</p>")

    titles = [t for t in record.get("titles") or [] if isinstance(t, dict) and t.get("label")]
    if titles:
        parts.append("<p>" + "<br>".join(
            escape(f"{t.get('emoji') or ''} {t['label']}".strip()) for t in titles) + "</p>")

    if record.get("installed") is False:
        note = str(record.get("installation_note") or "設置予定")
        parts.append(f"<p>🚧 設置前のポケふたです（{escape(note)}）</p>")

    if pokemons:
        meta = pokemon_meta or {}
        parts.append("<p><b>登場ポケモン</b><br>"
                     + "<br>".join(_pokemon_line(p, meta) for p in pokemons) + "</p>")

    rows = []
    if prefecture:
        rows.append(_row("都道府県", escape(prefecture)))
    if city:
        rows.append(_row("市区町村", escape(city)))
    building = landmark_label(record, municipality_label(record))
    if building:
        rows.append(_row("施設・場所", escape(building)))
    if record.get("place_detail"):
        rows.append(_row("設置場所", escape(str(record["place_detail"]))))
    address = record.get("address") or record.get("address_norm")
    if address:
        rows.append(_row("住所", escape(str(address))))
    if record.get("installed") is not False and record.get("installation_note"):
        rows.append(_row("お知らせ", escape(str(record["installation_note"]))))
    if rows:
        parts.append("<p><b>設置場所</b></p><table>" + "".join(rows) + "</table>")

    links = []
    if mid:
        links.append(_link(f"{SITE_URL}manholes/{quote(mid, safe='')}/", "詳細ページ（ポケふた図鑑）"))
    maps = google_maps_url(record)
    if maps:
        links.append(_link(maps, "経路案内（Google マップ）"))
    if mid and not record.get("provisional"):
        links.append(_link(f"https://pokefuta.com/manhole/{quote(mid, safe='')}", "みんなの写真（ポケふた写真館）"))
    official = str(record.get("detail_url") or "").replace("?is_modal=1", "")
    if official.startswith("https://"):
        links.append(_link(official, "公式サイト"))
    if links:
        parts.append("<p>" + "<br>".join(links) + "</p>")

    parts.append("</div>")
    return "".join(parts)


def _indent(elem: ET.Element, level: int = 0) -> None:
    indent = "\n" + "  " * level
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = indent + "  "
        child_count = len(elem)
        for index, child in enumerate(elem):
            _indent(child, level + 1)
            if not child.tail or not child.tail.strip():
                child.tail = indent + ("  " if index < child_count - 1 else "")
        if not elem.tail or not elem.tail.strip():
            elem.tail = indent
    else:
        if not elem.tail or not elem.tail.strip():
            elem.tail = indent


def build_kml(records: List[Dict[str, Any]], *, include_deleted: bool, document_name: str,
              image_dir: Path = IMAGE_DIR, icon_output_dir: Optional[Path] = None,
              photos: Optional[Dict[str, Dict[str, Any]]] = None, photo_credit: bool = False,
              pokemon_meta: Optional[Dict[str, Dict[str, Any]]] = None) -> ET.ElementTree:
    kml = ET.Element(f"{{{KML_NS}}}kml")
    document = ET.SubElement(kml, f"{{{KML_NS}}}Document")
    name_elem = ET.SubElement(document, f"{{{KML_NS}}}name")
    name_elem.text = document_name + (" (all statuses)" if include_deleted else " (active only)")

    def record_sort_key(rec: Dict[str, Any]):
        try:
            rid = int(rec.get("id", 0))
        except (TypeError, ValueError):
            rid = 0
        return (rid, rec.get("title") or "")

    for record in sorted(records, key=record_sort_key):
        status = record.get("status", "active")
        if not include_deleted and status != "active":
            continue
        lat = _safe_float(record.get("lat"))
        lng = _safe_float(record.get("lng"))
        if lat is None or lng is None:
            continue

        placemark = ET.SubElement(document, f"{{{KML_NS}}}Placemark")
        name = ET.SubElement(placemark, f"{{{KML_NS}}}name")
        name.text = _format_name(record)

        mid = str(record.get("id", "")).strip()
        # 吹き出しの写真は詳細ページのヒーローと同じ 720px の代表写真（無ければ写真なし）
        # photos を渡したときは、そこに ID がある（いま公開されている）蓋だけ
        photo_public = photos is None or mid in photos
        photo_url = (f"{SITE_URL}manhole/image/{quote(mid, safe='')}_latest.jpeg"
                     if mid and photo_public and (image_dir / f"{mid}_latest.jpeg").exists() else "")
        description = ET.SubElement(placemark, f"{{{KML_NS}}}description")
        description.text = _format_rich_description(
            record, photo_url=photo_url, photo=(photos or {}).get(mid) if photo_credit else None, pokemon_meta=pokemon_meta,
        )

        # 表の列（マイマップのデータ表・Google Earth の属性）と、マイマップの写真欄（gx_media_links）
        # KML の並び順は Style の後ろ・Point の前（下で placemark に足す）
        extended = ET.Element(f"{{{KML_NS}}}ExtendedData")
        fields = {
            "id": mid,
            "prefecture": record.get("prefecture") or "",
            "city": record.get("city") or "",
            "pokemons": ", ".join(str(p) for p in record.get("pokemons") or [] if p),
            "address": record.get("address") or record.get("address_norm") or "",
            "detail_page": f"{SITE_URL}manholes/{quote(mid, safe='')}/" if mid else "",
            "gx_media_links": photo_url,
        }
        for key, value in fields.items():
            if value:
                data = ET.SubElement(extended, f"{{{KML_NS}}}Data", {"name": key})
                ET.SubElement(data, f"{{{KML_NS}}}value").text = str(value)

        # KML is opened outside our site: use public, absolute URLs and PNG
        # transparency rather than relying on the map's CSS circle clipping.
        image_url = tile_image_url(mid, image_dir)
        if image_url:
            icon_name = Path(image_url).stem + ".png"
            if icon_output_dir is not None:
                _write_icon(image_dir / Path(image_url).name, icon_output_dir / icon_name)
            style = ET.SubElement(placemark, f"{{{KML_NS}}}Style")
            icon_style = ET.SubElement(style, f"{{{KML_NS}}}IconStyle")
            ET.SubElement(icon_style, f"{{{KML_NS}}}scale").text = "1"
            icon = ET.SubElement(icon_style, f"{{{KML_NS}}}Icon")
            ET.SubElement(icon, f"{{{KML_NS}}}href").text = ICON_BASE_URL + icon_name
            ET.SubElement(icon_style, f"{{{KML_NS}}}hotSpot", {
                "x": "0.5", "y": "0.5", "xunits": "fraction", "yunits": "fraction",
            })

        if len(extended):
            placemark.append(extended)
        point = ET.SubElement(placemark, f"{{{KML_NS}}}Point")
        coordinates = ET.SubElement(point, f"{{{KML_NS}}}coordinates")
        coordinates.text = f"{lng},{lat},0"

    _indent(kml)
    return ET.ElementTree(kml)


def _write_icon(source: Path, target: Path) -> None:
    from PIL import Image, ImageDraw, ImageOps

    # Antialias the circular edge; a light rim remains visible on the basemap.
    size, supersample = 64, 4
    large = size * supersample
    with Image.open(source) as image:
        image = ImageOps.fit(image.convert("RGBA"), (large, large), method=Image.Resampling.LANCZOS)
    mask = Image.new("L", (large, large))
    ImageDraw.Draw(mask).ellipse((0, 0, large - 1, large - 1), fill=255)
    image.putalpha(mask)
    ImageDraw.Draw(image).ellipse((2, 2, large - 3, large - 3), outline="white", width=4)
    target.parent.mkdir(parents=True, exist_ok=True)
    image.resize((size, size), Image.Resampling.LANCZOS).save(target, "PNG")


def main() -> None:
    args = _parse_args()
    input_path = Path(args.input)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    records = _load_records(input_path)
    tree = build_kml(records, include_deleted=args.include_deleted, document_name=args.document_name,
                     icon_output_dir=args.icon_output_dir, photos=load_photos(args.photos),
                     photo_credit=args.photo_credit,
                     pokemon_meta=load_pokemon_metadata(args.pokemon_metadata))
    tree.write(output_path, encoding="utf-8", xml_declaration=True)
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
