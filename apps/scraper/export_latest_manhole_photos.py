#!/usr/bin/env python3
"""
Export the latest photo URL for each manhole as JSON.

This intentionally uses only Python's standard library so it can be run
locally without adding project dependencies.

Example:
  export NEXT_PUBLIC_SUPABASE_URL="https://xxxxx.supabase.co"
  export SUPABASE_SERVICE_ROLE_KEY="xxxxx"
  export R2_PUBLIC_BASE_URL="https://images.pokefuta.com"
  python3 apps/scraper/export_latest_manhole_photos.py
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional


DEFAULT_OUTPUT = "public/data/latest-manhole-photos.json"
DEFAULT_BATCH_SIZE = 1000
DEFAULT_TIMEOUT = 30
DEFAULT_MANHOLE_COMMENT_DISPLAY_NAME = "tako"
# 代表を含む。図鑑の蓋の詳細に代表＋12枚を出す（公開写真は1蓋あたり中央値11枚、2026-11-05）。
# それより多い蓋は「写真館で全 N 枚を見る」へ（N は public_photo_count）
DEFAULT_GALLERY_LIMIT = 13
DEFAULT_FEATURED_PHOTO_OVERRIDES = "dataset/manhole_featured_photos.json"
# 図鑑の写真ギャラリー（/gallery/）の特集。写真館の /photos/plush・/photos/snow（PLUSH_PAGE_LIMIT）と同じ上限
# night（夜）・feet（足元）・landscape（風景ごと）は図鑑だけの特集（2026-12-20）
TAGGED_FEATURES = ("plush", "snow", "night", "feet", "landscape")
DEFAULT_TAGGED_LIMIT = 300
# 蓋の詳細の「みんなの写真」の上に出す分類。写真1枚は1つの分類にだけ入れる（枚数の少ない順に先に取る）
MANHOLE_GROUP_PRIORITY = ("snow", "plush", "landscape")
# 1つの分類に載せる枚数（詳細ページの1行）
MANHOLE_GROUP_LIMIT = 4
# 風景で先に出す写真の条件（ai_tags.lid の枠、写真の高さを 1 とする）。中心が上から7割より下、高さが3割以下
LANDSCAPE_LID_MIN_CENTER_Y = 0.7
LANDSCAPE_LID_MAX_HEIGHT = 0.3
# 特集の項目に残す ai_tags のキー。写真館の photoAiTags（タグの表示）と hasPlushClip・photoBoxZoom（切り抜き）が読むものだけ。
# model・rep_score などの採点の内部の値は載せない
TAGGED_AI_TAG_KEYS = (
    "plush", "plush_score", "plush_box", "snow", "lid", "crop", "lid_fits",
    "scene", "night", "person", "autumn", "feet",
    "plush_pokemon", "plush_pokemon_src",
)
# plush_pokemon（k11 の採点 quality_score/0.13.0 が書く、ぬいぐるみのポケモンの日本語名）の形
PLUSH_POKEMON_MAX_NAMES = 3
PLUSH_POKEMON_MAX_NAME_LENGTH = 20
PLUSH_POKEMON_SOURCES = ("human", "model")


def require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


def strip_trailing_slash(value: str) -> str:
    return value.rstrip("/")


def encode_storage_key(storage_key: str) -> str:
    return "/".join(urllib.parse.quote(part) for part in storage_key.split("/"))


def get_supabase_key() -> str:
    service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if service_role_key and not service_role_key.lower().startswith("placeholder"):
        return service_role_key
    anon_key = os.environ.get("NEXT_PUBLIC_SUPABASE_ANON_KEY")
    if anon_key:
        return anon_key
    raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY or NEXT_PUBLIC_SUPABASE_ANON_KEY is required")


def get_r2_public_base_url() -> str:
    value = os.environ.get("R2_PUBLIC_BASE_URL") or os.environ.get("R2_PUBLIC_URL")
    if not value:
        raise RuntimeError("R2_PUBLIC_BASE_URL or R2_PUBLIC_URL is required")
    return strip_trailing_slash(value)


def get_effective_r2_public_base_url() -> str:
    base_url = get_r2_public_base_url()
    if "r2.cloudflarestorage.com" not in base_url:
        return base_url

    parsed = urllib.parse.urlparse(base_url)
    if parsed.path and parsed.path != "/":
        return base_url

    bucket = require_env("R2_BUCKET")
    return f"{base_url}/{urllib.parse.quote(bucket)}"


def build_original_url(storage_key: str, base_url: str) -> str:
    encoded_key = encode_storage_key(storage_key)
    return f"{base_url}/{encoded_key}"


def parse_datetime(value: Optional[str]) -> datetime:
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)

    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def normalize_visit(visit: Any) -> dict[str, Any]:
    if isinstance(visit, list):
        return visit[0] if visit else {}
    return visit if isinstance(visit, dict) else {}


def photo_sort_date(photo: dict[str, Any]) -> datetime:
    visit = normalize_visit(photo.get("visit"))
    return parse_datetime(visit.get("shot_at") or photo.get("created_at"))


def _ai_tags(photo: dict[str, Any]) -> dict[str, Any]:
    tags = photo.get("ai_tags")
    return tags if isinstance(tags, dict) else {}


def _quality_score(photo: dict[str, Any]) -> Optional[float]:
    score = photo.get("quality_score")
    # NaN・無限大は未採点と同じ扱い（写真館の getManholePhotoScore と同じ）
    if isinstance(score, (int, float)) and not isinstance(score, bool) and math.isfinite(score):
        return float(score)
    return None


def _unit_box(value: Any) -> Optional[list[float]]:
    if not isinstance(value, list) or len(value) != 4:
        return None
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in value):
        return None
    x0, y0, x1, y1 = (float(v) for v in value)
    if x1 <= x0 or y1 <= y0:
        return None
    return [x0, y0, x1, y1]


def photo_lid(photo: dict[str, Any]) -> Optional[list[float]]:
    """k11 の採点が見つけた蓋の枠（photo.ai_tags.lid）。[x0, y0, x1, y1]（0〜1、表示の向き）。

    取り込み側が、蓋で正方形をいっぱいにした小さい画像（{id}_lid.jpeg）を作るのに使う
    （pokefuta 20261005100000_photo_ai_tags_lid.sql）。無い・形が違うときは None。
    """
    return _unit_box(_ai_tags(photo).get("lid"))


def photo_crop(photo: dict[str, Any]) -> Optional[list[float]]:
    """k11 の採点が決めた一覧の正方形の位置（photo.ai_tags.crop）。[x0, y0, x1, y1]（0〜1、表示の向き）。

    一辺が写真の短辺の正方形を蓋の枠の中心に寄せたもの（pokefuta 20261004120000_photo_ai_tags_crop.sql）。
    無い・形が違うときは None（取り込み側は真ん中の正方形で切る）。
    """
    crop = _ai_tags(photo).get("crop")
    if not isinstance(crop, list) or len(crop) != 4:
        return None
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in crop):
        return None
    x0, y0, x1, y1 = (float(v) for v in crop)
    if x1 <= x0 or y1 <= y0:
        return None
    return [x0, y0, x1, y1]


def _rep_score(photo: dict[str, Any]) -> Optional[float]:
    """代表写真の点（ai_tags.rep_score。大きいほど代表に向く）。k11 の manhole-score が quality_score/0.10.0 から書く。"""
    value = _ai_tags(photo).get("rep_score")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None


def _rank_tier(photo: dict[str, Any]) -> int:
    if photo.get("quality_eligible") is False:
        return 2
    return 1 if _quality_score(photo) is None else 0


def photo_rank_key(photo: dict[str, Any], by_rep: bool = False) -> tuple:
    """代表写真とギャラリーの並び（小さいほど先）。写真館の src/lib/manhole-photo-ranking.ts と同じ考え方。

      1. 段: 採点済みの候補 → 未採点（採点後の投稿）→ 採点で候補外（ブレ・白飛び・蓋が写っていない等）
      2. 採点済みの候補の中では、蓋が真ん中で正方形に収まる写真（ai_tags.scene = centered_clean かつ lid_fits）を先
      3. スコア（photo.quality_score）の高い順
      4. 撮影日（無ければ投稿日）の新しい順
    by_rep（蓋の採点済みの候補すべてに rep_score がある。rank_photos が決める）のときは、2・3 の代わりに
    「正方形に収まる（lid_fits）→ rep_score の高い順」。人が判定した比較（k11 manhole-score 2026-10-25-rep9v7）と同じ。
    写真館の「ひとこと付きを先」は、吹き出しを重ねる写真館の画面のための決まりなので入れない。
    スコアは k11 の manhole-score が毎朝 05:15 に書く（このジョブは 05:30）。
    """
    score = _quality_score(photo)
    tier = _rank_tier(photo)
    tags = _ai_tags(photo)
    date_key = -photo_sort_date(photo).timestamp()
    if by_rep and tier == 0:
        # rep_score が同じなら点数 → 新しい順（写真館の rankManholePhotos と同じ）
        return (tier, 0 if tags.get("lid_fits") is True else 1, -(_rep_score(photo) or 0.0), -(score or 0.0), date_key)
    centered = tags.get("scene") == "centered_clean" and tags.get("lid_fits") is True
    return (tier, 0 if tier == 0 and centered else 1, -(score or 0.0), date_key)


def rank_photos(photos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """1つの蓋の写真を並べる。採点済みの候補すべてに rep_score があるときだけ rep_score で並べる
    （1枚でも無いと点を比べられない。版の切り替え中・未採点の新着）。"""
    scored = [photo for photo in photos if _rank_tier(photo) == 0]
    by_rep = bool(scored) and all(_rep_score(photo) is not None for photo in scored)
    return sorted(photos, key=lambda photo: photo_rank_key(photo, by_rep))


def _lookup_user_info(
    user_info_by_auth_uid: dict[str, dict[str, Optional[str]]],
    user_id: Any,
) -> tuple[Optional[str], Optional[str]]:
    info = user_info_by_auth_uid.get(user_id) if isinstance(user_id, str) else None
    if not info:
        return None, None
    return info.get("display_name"), info.get("public_user_id")


def to_photo_entry(
    photo: dict[str, Any],
    base_url: str,
    user_info_by_auth_uid: dict[str, dict[str, Optional[str]]],
) -> dict[str, Any]:
    visit = normalize_visit(photo.get("visit"))
    storage_key = photo["storage_key"]
    original_url = build_original_url(storage_key, base_url)
    user_id = visit.get("user_id")
    display_name, public_user_id = _lookup_user_info(user_info_by_auth_uid, user_id)

    return {
        "manhole_id": photo["manhole_id"],
        "photo_id": photo["id"],
        "url": original_url,
        "original_url": original_url,
        "storage_key": storage_key,
        "content_type": photo.get("content_type"),
        "width": photo.get("width"),
        "height": photo.get("height"),
        "file_size": photo.get("file_size"),
        "created_at": photo.get("created_at"),
        "shot_at": visit.get("shot_at"),
        "comment": visit.get("comment"),
        "display_name": display_name,
        "public_user_id": public_user_id,
        "quality_score": _quality_score(photo),
        "crop": photo_crop(photo),
        "lid": photo_lid(photo),
    }


def to_gallery_entry(
    photo: dict[str, Any],
    base_url: str,
    user_info_by_auth_uid: dict[str, dict[str, Optional[str]]],
) -> dict[str, Any]:
    visit = normalize_visit(photo.get("visit"))
    storage_key = photo["storage_key"]
    user_id = visit.get("user_id")
    display_name, public_user_id = _lookup_user_info(user_info_by_auth_uid, user_id)

    return {
        "photo_id": photo["id"],
        "url": build_original_url(storage_key, base_url),
        "storage_key": storage_key,
        "content_type": photo.get("content_type"),
        "created_at": photo.get("created_at"),
        "shot_at": visit.get("shot_at"),
        "display_name": display_name,
        "public_user_id": public_user_id,
        "crop": photo_crop(photo),
    }


def public_gallery_photos(photos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """ギャラリーに出してよい写真（公開・風景でない）。"""
    return [
        photo
        for photo in photos
        if normalize_visit(photo.get("visit")).get("is_public")
        and photo.get("is_landscape") is not True
    ]


def select_gallery_photos(
    photos: list[dict[str, Any]],
    limit: int,
    featured_photo_id: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Pick public gallery photos, putting a curated representative first.

    The spec (pokefuta-tracker docs/MANHOLE_DETAIL_SPEC.md) requires the
    gallery to contain only is_public photos even when the export itself
    runs with --include-private. The rest are ordered by rank_photos
    (rep_score or score order, square-fitting / centered lids first). A missing/private featured photo
    safely falls back to the best-ranked public photo.
    """
    ordered = rank_photos(public_gallery_photos(photos))
    if featured_photo_id:
        featured = next(
            (photo for photo in ordered if str(photo.get("id")) == featured_photo_id),
            None,
        )
        if featured is not None:
            ordered = [featured, *(photo for photo in ordered if photo is not featured)]
    return ordered[:limit]


def has_shot_location(photo: dict[str, Any]) -> bool:
    """訪問に撮影位置（visit.shot_location）があるか。位置のある投稿は、投稿したときに登録の蓋との距離で確かめている。"""
    return normalize_visit(photo.get("visit")).get("shot_location") is not None


def representative_photo_id(
    photos: list[dict[str, Any]],
    featured_photo_id: Optional[str] = None,
) -> Optional[str]:
    """代表写真（ギャラリーの先頭）にする写真の id。

    人が選んだ代表（manhole_featured_photos.json）が公開の写真にあればそれ。無ければ、公開写真の並び
    （rank_photos）のうち撮影位置のある最初の写真。位置の無い投稿（マンホール詳細から位置なしで投稿できる、
    pokefuta #398）は距離で確かめていないので、別の蓋の写真が混ざっていても代表に出さない
    （2026-12-23、326 に入った 325 の写真が 326 の代表になっていた）。位置のある写真が1枚も無ければ並びの先頭。
    """
    ordered = rank_photos(public_gallery_photos(photos))
    if featured_photo_id and any(str(photo.get("id")) == featured_photo_id for photo in ordered):
        return featured_photo_id
    located = next((photo for photo in ordered if has_shot_location(photo)), None)
    chosen = located or (ordered[0] if ordered else None)
    return str(chosen.get("id")) if chosen is not None else None


def load_featured_photo_overrides(path: Optional[str]) -> dict[str, str]:
    """Load {manhole_id: photo_id}; an absent file means no overrides."""
    if not path:
        return {}
    override_path = Path(path)
    if not override_path.exists():
        return {}
    with override_path.open(encoding="utf-8") as source:
        raw = json.load(source)
    if not isinstance(raw, dict):
        raise ValueError(f"Featured photo overrides must be a JSON object: {override_path}")

    overrides: dict[str, str] = {}
    for manhole_id, photo_id in raw.items():
        if str(manhole_id).startswith("_"):
            continue  # _comment などの説明
        manhole_key = str(manhole_id).strip()
        photo_key = str(photo_id).strip()
        if not manhole_key.isdigit() or not photo_key:
            raise ValueError(
                f"Invalid featured photo override {manhole_id!r}: {photo_id!r}"
            )
        overrides[manhole_key] = photo_key
    return overrides


def has_plush_clip(photo: dict[str, Any]) -> bool:
    """蓋とぬいぐるみをそれぞれ切り抜けるか（lid・plush_box・crop がそろっている）。写真館の hasPlushClip と同じ。"""
    tags = _ai_tags(photo)
    return bool(_unit_box(tags.get("lid")) and _unit_box(tags.get("plush_box")) and _unit_box(tags.get("crop")))


def valid_plush_pokemon(tags: Any) -> Optional[tuple[list[str], str]]:
    """(ポケモン名の配列, 判定元) 。plush_pokemon と plush_pokemon_src が対で正しい形のときだけ。

    配列は文字列 1〜3件（各 1〜20 文字）、判定元は human か model。どちらかが欠ける・崩れているときは None
    （両方とも載せない。判定元の分からない名前をページに出さないため）。
    """
    if not isinstance(tags, dict):
        return None
    names = tags.get("plush_pokemon")
    src = tags.get("plush_pokemon_src")
    if src not in PLUSH_POKEMON_SOURCES or not isinstance(names, list):
        return None
    if not 1 <= len(names) <= PLUSH_POKEMON_MAX_NAMES:
        return None
    for name in names:
        if not isinstance(name, str) or not name.strip() or len(name) > PLUSH_POKEMON_MAX_NAME_LENGTH:
            return None
    return [name for name in names], src


def tagged_features_of(photo: dict[str, Any]) -> list[str]:
    """この写真が入る特集（公開の訪問の写真だけ）。ぬいぐるみは切り抜けるものだけ（写真館の /photos/plush と同じ）。"""
    if not normalize_visit(photo.get("visit")).get("is_public"):
        return []
    tags = _ai_tags(photo)
    features = []
    if tags.get("plush") is True and has_plush_clip(photo):
        features.append("plush")
    if tags.get("snow") is True:
        features.append("snow")
    # 夜は撮影時刻と蓋の位置から求めた太陽高度（AI ではない）。足元は k11 の公開用属性モデル
    if tags.get("night") is True:
        features.append("night")
    if tags.get("feet") is True:
        features.append("feet")
    # 風景ごと: 投稿者が「周辺の風景」を選んだ写真か、AI の scene が landscape（写真館の「風景」タグ）
    if photo.get("is_landscape") is True or tags.get("scene") == "landscape":
        features.append("landscape")
    return features


def _tagged_ai_tags(photo: dict[str, Any]) -> dict[str, Any]:
    tags = _ai_tags(photo)
    result = {
        key: tags[key] for key in TAGGED_AI_TAG_KEYS
        if key in tags and key not in ("plush_pokemon", "plush_pokemon_src")
    }
    plush_pokemon = valid_plush_pokemon(tags)
    if plush_pokemon:
        result["plush_pokemon"], result["plush_pokemon_src"] = plush_pokemon
    return result


def is_plush_pokemon_photo(photo: dict[str, Any]) -> bool:
    """ポケモンのページ「ぬいぐるみと旅したポケふた」に使える写真（公開の訪問で、plush_pokemon が正しい形）。"""
    return bool(
        normalize_visit(photo.get("visit")).get("is_public")
        and valid_plush_pokemon(_ai_tags(photo))
    )


def to_tagged_entry(
    photo: dict[str, Any],
    user_info_by_auth_uid: dict[str, dict[str, Optional[str]]],
) -> dict[str, Any]:
    """特集の1枚。写真館の PlushPhoto（src/lib/plush-photos.ts）に合わせる。

    訪問の id は載せない（公開リポジトリに利用者の行動の識別子を残さない。Codex の指摘 #895）。

    蓋の表示名・ポケモンは載せない（読む側が manholes.json・pokefuta.ndjson の manhole_id で引く）。
    投稿者は表示名と公開IDだけ。auth の user_id・storage_key・画像の URL・位置情報は出さない
    （画像は写真館の /api/photo/{id} が配るたびに公開かを確かめる）。
    """
    visit = normalize_visit(photo.get("visit"))
    display_name, public_user_id = _lookup_user_info(user_info_by_auth_uid, visit.get("user_id"))
    plush_score = _ai_tags(photo).get("plush_score")
    return {
        "id": photo["id"],
        "manhole_id": photo["manhole_id"],
        "is_landscape": photo.get("is_landscape") is True,
        "plush_score": (
            float(plush_score)
            if isinstance(plush_score, (int, float)) and not isinstance(plush_score, bool) and math.isfinite(plush_score)
            else 0.0
        ),
        "created_at": photo.get("created_at"),
        "shot_at": visit.get("shot_at"),
        "poster_name": display_name.strip() if isinstance(display_name, str) and display_name.strip() else None,
        "poster_public_id": public_user_id,
        "ai_tags": _tagged_ai_tags(photo),
    }


def _created_key(photo: dict[str, Any]) -> tuple[float, str]:
    return (parse_datetime(photo.get("created_at")).timestamp(), str(photo.get("id") or ""))


def order_tagged(feature: str, photos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """特集の並び。写真館の各ページと同じ。

    ぬいぐるみ: 投稿の新しい順（新しく上がった写真が上）
    雪・夜: 撮影日（無ければ投稿日）の新しい順、同じなら投稿の新しい順（sortByShotAtDesc。季節・時刻の写真なので）
    足元・風景: 投稿の新しい順
    上限で切るのはこの並びの後（写真館は投稿の新しい順で切ってから並べ直していた）。
    """
    if feature in ("snow", "night"):
        return sorted(
            photos,
            key=lambda photo: (photo_sort_date(photo).timestamp(), *_created_key(photo)),
            reverse=True,
        )
    return sorted(photos, key=_created_key, reverse=True)


def build_tagged_payload(
    tagged_photos: dict[str, list[dict[str, Any]]],
    user_info_by_auth_uid: dict[str, dict[str, Optional[str]]],
    generated_at: str,
    limit: int,
    plush_pokemon_photos: Optional[list[dict[str, Any]]] = None,
    representative_ids: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    features = {}
    for feature in TAGGED_FEATURES:
        ordered = order_tagged(feature, tagged_photos.get(feature, []))
        features[feature] = {
            # 上限で切る前の枚数
            "total": len(ordered),
            "photos": [to_tagged_entry(photo, user_info_by_auth_uid) for photo in ordered[:limit]],
        }
    # ポケモンのページ用。ぬいぐるみのポケモン名が付いた写真は features.plush の上限（limit）の外でも全部入れる
    # （features.plush に混ぜると /gallery/plush/ の枚数・上限の注記が変わるので別のキー）。投稿の新しい順
    ordered_named = order_tagged("plush", plush_pokemon_photos or [])
    return {
        "success": True,
        "generated_at": generated_at,
        "limit": limit,
        "features": features,
        "plush_pokemon": {
            "total": len(ordered_named),
            "photos": [to_named_plush_entry(photo, user_info_by_auth_uid) for photo in ordered_named],
        },
        "by_manhole": build_manhole_groups(
            tagged_photos, user_info_by_auth_uid, plush_pokemon_photos, representative_ids,
        ),
    }


def landscape_rank(photo: dict[str, Any]) -> int:
    """蓋の詳細・旅ページの風景の並び。小さいほど先（同じなら投稿の新しい順）。外さずに後ろへ回すだけ。

    0: 蓋が小さく下のほうに写る（建物や海など周りも写っていて、場所が分かることが多い）
    1: それ以外（蓋の枠が無い写真も）
    2: 人が写っている
    """
    if _ai_tags(photo).get("person") is True:
        return 2
    lid = photo_lid(photo)
    if lid and (lid[1] + lid[3]) / 2 >= LANDSCAPE_LID_MIN_CENTER_Y and lid[3] - lid[1] <= LANDSCAPE_LID_MAX_HEIGHT:
        return 0
    return 1


def build_manhole_groups(
    tagged_photos: dict[str, list[dict[str, Any]]],
    user_info_by_auth_uid: dict[str, dict[str, Optional[str]]],
    plush_pokemon_photos: Optional[list[dict[str, Any]]] = None,
    representative_ids: frozenset[str] = frozenset(),
) -> dict[str, dict[str, dict[str, Any]]]:
    """蓋の詳細に出す分類ごとの写真 {manhole_id: {分類: {"total", "photos"}}}。

    features は全国で limit 枚までなので、古い写真しか無い蓋が抜ける。こちらは蓋ごとに拾う。
    ぬいぐるみは、切り抜けなくてもポケモン名の付いた写真（plush_pokemon_photos）を含める。
    代表写真（representative_ids）はページの一番上に出るので、写真にも総数にも入れない。
    """
    named = [photo for photo in plush_pokemon_photos or [] if _ai_tags(photo).get("plush") is True]
    sources = {**tagged_photos, "plush": [*tagged_photos.get("plush", []), *named]}
    groups: dict[str, dict[str, dict[str, Any]]] = {}
    seen: set[str] = set(representative_ids)
    for feature in MANHOLE_GROUP_PRIORITY:
        ordered = order_tagged(feature, sources.get(feature, []))
        if feature == "landscape":
            ordered = sorted(ordered, key=landscape_rank)
        for photo in ordered:
            photo_id = str(photo["id"])
            if photo_id in seen:
                continue
            seen.add(photo_id)
            group = groups.setdefault(str(photo["manhole_id"]), {}).setdefault(feature, {"total": 0, "photos": []})
            group["total"] += 1
            if len(group["photos"]) < MANHOLE_GROUP_LIMIT:
                group["photos"].append(to_manhole_group_entry(photo, user_info_by_auth_uid, feature))
    return groups


def to_manhole_group_entry(
    photo: dict[str, Any],
    user_info_by_auth_uid: dict[str, dict[str, Optional[str]]],
    feature: str,
) -> dict[str, Any]:
    """詳細ページが使う項目だけ。切り抜きの枠はぬいぐるみだけが使う。"""
    entry = to_tagged_entry(photo, user_info_by_auth_uid)
    tags = entry.pop("ai_tags")
    for key in ("manhole_id", "plush_score"):
        entry.pop(key, None)
    if feature == "plush":
        entry["ai_tags"] = {key: tags[key] for key in ("lid", "plush_box", "crop") if key in tags}
    return entry


# ポケモンのページは投稿者を表示しないので、名前付きの写真の項目には載せない。
# ひとことは to_tagged_entry がもう載せない（artifact の photo_comments で渡す）
NAMED_PLUSH_OMIT_KEYS = ("poster_name", "poster_public_id")


def to_named_plush_entry(
    photo: dict[str, Any],
    user_info_by_auth_uid: dict[str, dict[str, Optional[str]]],
) -> dict[str, Any]:
    entry = to_tagged_entry(photo, user_info_by_auth_uid)
    for key in NAMED_PLUSH_OMIT_KEYS:
        entry.pop(key, None)
    return entry


def supabase_get(
    path: str,
    query: dict[str, str],
    batch_size: int,
    offset: int,
    timeout: int,
) -> list[dict[str, Any]]:
    supabase_url = strip_trailing_slash(require_env("NEXT_PUBLIC_SUPABASE_URL"))
    service_role_key = get_supabase_key()

    params = dict(query)
    params["limit"] = str(batch_size)
    params["offset"] = str(offset)

    url = f"{supabase_url}/rest/v1/{path}?{urllib.parse.urlencode(params, safe='(),.!:*')}"
    request = urllib.request.Request(
        url,
        headers={
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
            "Accept": "application/json",
        },
    )

    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def iter_supabase_rows(
    path: str,
    query: dict[str, str],
    batch_size: int,
    timeout: int,
) -> Iterator[dict[str, Any]]:
    offset = 0

    while True:
        batch = supabase_get(path, query, batch_size, offset, timeout)
        yield from batch

        if len(batch) < batch_size:
            break
        offset += batch_size


def iter_photos(include_private: bool, batch_size: int, timeout: int) -> Iterator[dict[str, Any]]:
    """公開写真を風景の写真も含めて全部読む。

    風景の写真は蓋の代表・ギャラリーには使わない（build_payloads が外す）。特集は風景の写真も出し、
    /gallery/landscape/ には風景の写真が全部入るので、2026-12-20 から絞らずに読む
    （それまでは特集のタグの付いた風景だけを足していた。2026-11-23 時点で風景 43枚）。
    """
    select_visit = (
        "visit(shot_at,is_public,user_id,comment,shot_location)"
        if include_private
        else "visit!inner(shot_at,is_public,user_id,comment,shot_location)"
    )
    query = {
        "select": (
            "id,manhole_id,storage_key,content_type,width,height,file_size,created_at,is_landscape,"
            f"quality_score,quality_eligible,ai_tags,{select_visit}"
        ),
        "manhole_id": "not.is.null",
        "storage_key": "not.is.null",
        "order": "created_at.desc,id.desc",
    }

    if not include_private:
        query["visit.is_public"] = "eq.true"

    yield from iter_supabase_rows("photo", query, batch_size, timeout)


def iter_review_visits(batch_size: int, timeout: int) -> Iterator[dict[str, Any]]:
    """ひとことの付いた公開訪問（詳細ページの「訪れた人のひとこと」用）。

    写真の読み込み（iter_photos）は風景を外しているので、風景だけの訪問のひとことが落ちる
    （2026-11-28 のダンプで 2000 件中 192 件）。ひとことは訪問の値なので visit から直接読む。
    """
    query = {
        "select": "id,manhole_id,user_id,comment,shot_at,created_at,photo(id,is_landscape)",
        "is_public": "eq.true",
        "manhole_id": "not.is.null",
        "comment": "not.is.null",
        "order": "created_at.desc,id.desc",
    }
    yield from iter_supabase_rows("visit", query, batch_size, timeout)


def build_reviews_payload(
    visits: list[dict[str, Any]],
    user_info_by_auth_uid: dict[str, dict[str, Optional[str]]],
    generated_at: str,
) -> dict[str, Any]:
    """build/manhole-reviews.json の中身（コミットしない。artifact で pages-deploy.yml に渡す）。公開訪問のひとことを原文のまま、蓋ごとに新しい順で並べる。

    出す利用者の情報は表示名と public_user_id まで（auth の user_id は出さない）。
    photo_ids は蓋の写真（風景を除く）で、詳細ページがギャラリーの画像と突き合わせるのに使う。
    photo_comments は写真の id → その訪問のひとこと（風景の写真も含む）。図鑑の写真ギャラリー（/gallery/）の
    写真カードのひとこと。tagged-photos.json はコミットされるので、ひとことはこちらで渡す（2026-12-20）。
    数字だけ・定型文の除外は生成側（manhole_reviews.py）でやる。
    """
    reviews: dict[str, list[dict[str, Any]]] = {}
    photo_comments: dict[str, str] = {}
    for visit in visits:
        comment = visit.get("comment")
        manhole_id = visit.get("manhole_id")
        if not isinstance(comment, str) or not comment.strip() or manhole_id is None:
            continue
        display_name, public_user_id = _lookup_user_info(user_info_by_auth_uid, visit.get("user_id"))
        photos = visit.get("photo") if isinstance(visit.get("photo"), list) else []
        for photo in photos:
            if isinstance(photo, dict) and photo.get("id"):
                photo_comments[str(photo["id"])] = comment.strip()
        reviews.setdefault(str(int(manhole_id)), []).append({
            "comment": comment.strip(),
            "display_name": display_name,
            "public_user_id": public_user_id,
            "shot_at": visit.get("shot_at"),
            "created_at": visit.get("created_at"),
            "photo_ids": [
                str(photo["id"]) for photo in photos
                if isinstance(photo, dict) and photo.get("id") and photo.get("is_landscape") is not True
            ],
        })
    for entries in reviews.values():
        entries.sort(key=lambda r: str(r.get("shot_at") or r.get("created_at") or ""), reverse=True)
    return {
        "generated_at": generated_at,
        "source": "pokefuta visit.comment (is_public)",
        "count": sum(len(entries) for entries in reviews.values()),
        "reviews": {key: reviews[key] for key in sorted(reviews, key=int)},
        "photo_comments": {key: photo_comments[key] for key in sorted(photo_comments)},
    }


def chunked(values: list[str], size: int) -> Iterator[list[str]]:
    for index in range(0, len(values), size):
        yield values[index:index + size]


def fetch_user_info(
    auth_uids: set[str],
    batch_size: int,
    timeout: int,
) -> dict[str, dict[str, Optional[str]]]:
    """Map auth_uid -> {display_name, public_user_id (app_user.id)}."""
    user_info_by_auth_uid: dict[str, dict[str, Optional[str]]] = {}
    ids = sorted(auth_uids)

    for id_batch in chunked(ids, 100):
        query = {
            "select": "id,auth_uid,display_name",
            "auth_uid": f"in.({','.join(id_batch)})",
        }

        for user in iter_supabase_rows("app_user", query, batch_size, timeout):
            auth_uid = user.get("auth_uid")
            if isinstance(auth_uid, str):
                user_info_by_auth_uid[auth_uid] = {
                    "display_name": user.get("display_name"),
                    "public_user_id": user.get("id"),
                }

    return user_info_by_auth_uid


def fetch_auth_uids_by_display_name(
    display_name: str,
    batch_size: int,
    timeout: int,
) -> set[str]:
    query = {
        "select": "auth_uid,display_name",
        "display_name": f"eq.{display_name}",
    }

    auth_uids: set[str] = set()
    for user in iter_supabase_rows("app_user", query, batch_size, timeout):
        auth_uid = user.get("auth_uid")
        if isinstance(auth_uid, str):
            auth_uids.add(auth_uid)

    return auth_uids


def fetch_manhole_comments_by_display_name(
    display_name: str,
    batch_size: int,
    timeout: int,
) -> dict[str, list[dict[str, Any]]]:
    auth_uids = fetch_auth_uids_by_display_name(display_name, batch_size, timeout)
    if not auth_uids:
        return {}

    comments_by_manhole_id: dict[str, list[dict[str, Any]]] = {}

    for id_batch in chunked(sorted(auth_uids), 100):
        query = {
            "select": "id,manhole_id,user_id,content,created_at,updated_at",
            "user_id": f"in.({','.join(id_batch)})",
            "parent_comment_id": "is.null",
            "order": "manhole_id.asc,created_at.asc,id.asc",
        }

        for comment in iter_supabase_rows("manhole_comment", query, batch_size, timeout):
            manhole_id = comment.get("manhole_id")
            if manhole_id is None:
                continue

            key = str(manhole_id)
            comments_by_manhole_id.setdefault(key, []).append(
                {
                    "id": comment.get("id"),
                    "manhole_id": manhole_id,
                    "content": comment.get("content"),
                    "created_at": comment.get("created_at"),
                    "updated_at": comment.get("updated_at"),
                    "display_name": display_name,
                }
            )

    return {
        manhole_id: comments_by_manhole_id[manhole_id]
        for manhole_id in sorted(comments_by_manhole_id, key=lambda value: int(value))
    }


def build_payload(
    include_private: bool,
    batch_size: int,
    timeout: int,
    manhole_comment_display_name: str,
    gallery_limit: int,
    featured_photo_overrides: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    return build_payloads(
        include_private, batch_size, timeout, manhole_comment_display_name,
        gallery_limit, featured_photo_overrides,
    )[0]


def build_payloads(
    include_private: bool,
    batch_size: int,
    timeout: int,
    manhole_comment_display_name: str,
    gallery_limit: int,
    featured_photo_overrides: Optional[dict[str, str]] = None,
    tagged_limit: int = DEFAULT_TAGGED_LIMIT,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """(latest-manhole-photos.json, api/tagged-photos.json) の中身。写真は1回だけ読む。"""
    base_url = get_effective_r2_public_base_url()
    photos_by_manhole_id: dict[int, list[dict[str, Any]]] = {}
    photo_user_ids: set[str] = set()
    tagged_photos: dict[str, list[dict[str, Any]]] = {feature: [] for feature in TAGGED_FEATURES}
    plush_pokemon_photos: list[dict[str, Any]] = []

    for photo in iter_photos(include_private=include_private, batch_size=batch_size, timeout=timeout):
        visit = normalize_visit(photo.get("visit"))
        user_id = visit.get("user_id")
        features = tagged_features_of(photo)
        for feature in features:
            tagged_photos[feature].append(photo)
        named = is_plush_pokemon_photo(photo)
        if named:
            plush_pokemon_photos.append(photo)
        # 防御的にここでも除外。手動代表指定やフォールバックで風景を採用しない。
        # 風景の閲覧は写真館の既存ギャラリーが担当する（特集にだけ入る）。
        if photo.get("is_landscape") is True:
            if (features or named) and isinstance(user_id, str):
                photo_user_ids.add(user_id)
            continue
        if isinstance(user_id, str):
            photo_user_ids.add(user_id)

        photos_by_manhole_id.setdefault(int(photo["manhole_id"]), []).append(photo)

    user_info_by_auth_uid = fetch_user_info(photo_user_ids, batch_size, timeout)

    photos: dict[str, dict[str, Any]] = {}
    featured_photo_overrides = featured_photo_overrides or {}
    for manhole_id in sorted(photos_by_manhole_id):
        manhole_photos = rank_photos(photos_by_manhole_id[manhole_id])
        featured_photo_id = featured_photo_overrides.get(str(manhole_id))
        # 代表は人が選んだ写真、無ければ撮影位置のある最初の写真（representative_photo_id）。ギャラリーの先頭にも置く
        lead_photo_id = representative_photo_id(manhole_photos, featured_photo_id)
        selected_photos = select_gallery_photos(
            manhole_photos,
            gallery_limit,
            featured_photo_id=lead_photo_id,
        )
        # 代表はギャラリーの件数（--gallery-limit 0 もある）に関係なく、公開写真の並びから選ぶ
        best = select_gallery_photos(manhole_photos, 1, featured_photo_id=lead_photo_id)
        representative = best[0] if best else manhole_photos[0]
        entry = to_photo_entry(representative, base_url, user_info_by_auth_uid)
        entry["representative_source"] = (
            "curated" if featured_photo_id and str(representative.get("id")) == featured_photo_id
            else "score"
        )
        entry["gallery"] = [
            to_gallery_entry(photo, base_url, user_info_by_auth_uid)
            for photo in selected_photos
        ]
        # ギャラリーは gallery_limit で切るので、写真館にある公開写真の本当の枚数は別に持つ
        entry["public_photo_count"] = len(public_gallery_photos(manhole_photos))
        photos[str(manhole_id)] = entry
    manhole_comments = fetch_manhole_comments_by_display_name(
        manhole_comment_display_name,
        batch_size,
        timeout,
    )

    generated_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    tagged = build_tagged_payload(
        tagged_photos, user_info_by_auth_uid, generated_at, tagged_limit, plush_pokemon_photos,
        frozenset(str(entry["photo_id"]) for entry in photos.values()),
    )
    return {
        "generated_at": generated_at,
        "source": "pokefuta photo table",
        "image": {
            "r2_public_base_url": base_url,
        },
        "count": len(photos),
        "photos": photos,
        "manhole_comments": manhole_comments,
    }, tagged


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export latest photo URLs by manhole ID as JSON.",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=os.environ.get("OUTPUT_PATH", DEFAULT_OUTPUT),
        help=f"Output JSON path. Default: {DEFAULT_OUTPUT}",
    )
    parser.add_argument(
        "--include-private",
        action="store_true",
        default=os.environ.get("INCLUDE_PRIVATE_PHOTOS") == "true",
        help="Include photos attached to private visits.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=int(os.environ.get("PHOTO_EXPORT_BATCH_SIZE", DEFAULT_BATCH_SIZE)),
        help=f"Supabase page size. Default: {DEFAULT_BATCH_SIZE}",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Write compact JSON.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=int(os.environ.get("PHOTO_EXPORT_TIMEOUT", DEFAULT_TIMEOUT)),
        help=f"HTTP request timeout in seconds. Default: {DEFAULT_TIMEOUT}",
    )
    parser.add_argument(
        "--manhole-comment-display-name",
        default=os.environ.get("MANHOLE_COMMENT_DISPLAY_NAME", DEFAULT_MANHOLE_COMMENT_DISPLAY_NAME),
        help=f"Include manhole comments posted by this display_name. Default: {DEFAULT_MANHOLE_COMMENT_DISPLAY_NAME}",
    )
    parser.add_argument(
        "--gallery-limit",
        type=int,
        default=int(os.environ.get("PHOTO_EXPORT_GALLERY_LIMIT", DEFAULT_GALLERY_LIMIT)),
        help=f"Max public photos per manhole in the gallery array. Default: {DEFAULT_GALLERY_LIMIT}",
    )
    parser.add_argument(
        "--featured-photo-overrides",
        default=os.environ.get(
            "FEATURED_PHOTO_OVERRIDES",
            DEFAULT_FEATURED_PHOTO_OVERRIDES,
        ),
        help=(
            "JSON object mapping manhole IDs to representative photo IDs. "
            f"Default: {DEFAULT_FEATURED_PHOTO_OVERRIDES}"
        ),
    )
    parser.add_argument(
        "--tagged-output",
        default=os.environ.get("TAGGED_OUTPUT_PATH"),
        help="図鑑の写真ギャラリーの特集（ぬいぐるみ・雪）を書き出す JSON。指定したときだけ書く",
    )
    parser.add_argument(
        "--reviews-output",
        default=os.environ.get("REVIEWS_OUTPUT_PATH"),
        help="蓋ごとの訪れた人のひとこと（公開訪問の visit.comment）を書き出す JSON。指定したときだけ書く",
    )
    return parser.parse_args()


def write_json(path: Path, payload: dict[str, Any], compact: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as output:
        json.dump(payload, output, ensure_ascii=False, indent=None if compact else 2)
        output.write("\n")


def main() -> None:
    args = parse_args()
    featured_photo_overrides = load_featured_photo_overrides(
        args.featured_photo_overrides
    )
    if args.tagged_output and args.include_private:
        # 特集は公開の訪問だけから作る（tagged_features_of）が、念のため非公開も読む実行では書かない
        raise RuntimeError("--tagged-output cannot be combined with --include-private")
    payload, tagged = build_payloads(
        include_private=args.include_private,
        batch_size=args.batch_size,
        timeout=args.timeout,
        manhole_comment_display_name=args.manhole_comment_display_name,
        gallery_limit=args.gallery_limit,
        featured_photo_overrides=featured_photo_overrides,
    )

    output_path = Path(args.output)
    write_json(output_path, payload, args.compact)
    print(f"Exported {payload['count']} latest manhole photos to {output_path}", file=sys.stderr)

    if args.tagged_output:
        tagged_path = Path(args.tagged_output)
        # 特集はページ（/gallery/）の生成でそのまま読むので、1行に詰めて小さくする
        write_json(tagged_path, tagged, compact=True)
        counts = ", ".join(
            f"{feature} {len(entry['photos'])}/{entry['total']}" for feature, entry in tagged["features"].items()
        )
        print(f"Exported tagged photos ({counts}) to {tagged_path}", file=sys.stderr)

    if args.reviews_output:
        export_reviews(Path(args.reviews_output), args.batch_size, args.timeout, payload["generated_at"])


def export_reviews(reviews_path: Path, batch_size: int, timeout: int, generated_at: str) -> bool:
    """口コミを書き出す。失敗しても日次の写真同期は止めない（警告だけ出し、ファイルは書かない）。

    口コミは後から足した機能で、ここが落ちて写真の取り込み・データ更新・デプロイまで止まるのは
    割に合わない（PR #929 の Codex レビュー）。書けなかった日は artifact が上がらず、
    pages-deploy.yml は直近の日次の artifact か、口コミの欄なしで出す。
    """
    try:
        visits = list(iter_review_visits(batch_size, timeout))
        user_ids = {v["user_id"] for v in visits if isinstance(v.get("user_id"), str)}
        user_info = fetch_user_info(user_ids, batch_size, timeout)
        reviews = build_reviews_payload(visits, user_info, generated_at)
    except Exception as exc:  # noqa: BLE001 — どの失敗でも同期は続ける
        print(f"::warning::口コミを書き出せなかった（写真の同期は続ける）: {exc}", file=sys.stderr)
        return False
    # 生成（generate_manhole_pages.py）で読むだけ。公開サイトには置かない
    write_json(reviews_path, reviews, compact=True)
    print(
        f"Exported {reviews['count']} reviews for {len(reviews['reviews'])} manholes to {reviews_path}",
        file=sys.stderr,
    )
    return True


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
