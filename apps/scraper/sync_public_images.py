#!/usr/bin/env python3
"""公開写真の縮小版を img.pokefuta.com（R2 の公開バケットの u/）へ置く・消す。

import-manhole-photos.yml（Daily Supabase Data Sync）の public-images ジョブから1日1回動く。

台帳は Supabase の public_image_copy（写真館の supabase/migrations/20270101130000_public_image_copy.sql）。
公開でなくなった写真には DB のトリガーが「撤去待ち」の印を付けるので、ここは印の付いた物を消し、頼まれた種類だけを置く。
守る順番は2つだけ:
  - 置く: 台帳に書く → 置く → まだ公開中か確かめて確定する（違えば撤去待ち）
  - 消す: バケットから消す → 台帳の行を消す
どこで止まっても、置いた物は必ず台帳に残るので次の回が消せる。

本番 DB へ書くのは台帳用の関数 public_image_* だけ。ほかの表・関数へ広げない（写真館の CLAUDE.md の例外として決めた範囲）。
バケットは u/ の下だけを触る。同じバケットの manhole/image/ は pages-deploy.yml が管理している。

環境変数:
  SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY
  R2_ENDPOINT / R2_BUCKET / R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY … 原本バケット（読むだけ）
  R2_WRITE_PUBLIC_ACCESS_KEY_ID / R2_WRITE_PUBLIC_SECRET_ACCESS_KEY … 公開バケットの読み書き
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import struct
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, urlparse

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from apps.tools.import_latest_manhole_photos import build_r2_object_url, signing_key  # noqa: E402

PUBLIC_BUCKET = "pokefuta-public-images"
PREFIX = "u/"
# 非公開にした後もブラウザと CDN に残る時間の上限。消すときに個別の purge はしない
CACHE_CONTROL = "public, max-age=3600"
MAX_BYTES = 500 * 1024
PAGE = 1000
WORKERS = 8
# 台帳の予約（10分）は受け取った時点から進むので、待たせずに処理できる数だけ受け取る
BATCH = WORKERS
# 受け取ってからこの秒数を過ぎたら置かない（予約が切れて台帳から消えた後に届くのを防ぐ）
PUT_BY = 240
TIMEOUT = 20
RPC_PREFIX = "public_image_"
UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def small_key(storage_key: str) -> str | None:
    """原本のキーから縮小版のキーを求める（写真館の deriveSmallKey と同じ規則）。"""
    for original, small in (("photos/design/original/", "photos/design/small/"), ("photos/original/", "photos/small/")):
        if storage_key.startswith(original):
            return small + re.sub(r"\.[^./]+$", ".webp", storage_key[len(original):])
    return None


def is_publishable_webp(body: bytes) -> bool:
    """縮小版として出してよい中身か。大きすぎる物・WebP でない物・EXIF / XMP 付きは置かない。"""
    if not 16 <= len(body) <= MAX_BYTES or body[:4] != b"RIFF" or body[8:12] != b"WEBP":
        return False
    at = 12
    while at + 8 <= len(body):
        if body[at:at + 4] in (b"EXIF", b"XMP "):
            return False
        size = struct.unpack_from("<I", body, at + 4)[0]
        at += 8 + size + size % 2
    return True


def presign(method: str, url: str, access_key: str, secret_key: str, query: dict[str, str] | None = None) -> str:
    """R2 への1回分の署名付き URL（60秒）。"""
    parsed = urlparse(url)
    now = dt.datetime.now(dt.timezone.utc)
    scope = f"{now:%Y%m%d}/auto/s3/aws4_request"
    pairs = {
        **(query or {}),
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": f"{access_key}/{scope}",
        "X-Amz-Date": f"{now:%Y%m%dT%H%M%SZ}",
        "X-Amz-Expires": "60",
        "X-Amz-SignedHeaders": "host",
    }
    canonical_query = "&".join(f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in sorted(pairs.items()))
    path = quote(parsed.path, safe="/")
    request = "\n".join([method, path, canonical_query, f"host:{parsed.netloc}\n", "host", "UNSIGNED-PAYLOAD"])
    to_sign = "\n".join(["AWS4-HMAC-SHA256", f"{now:%Y%m%dT%H%M%SZ}", scope, hashlib.sha256(request.encode()).hexdigest()])
    signature = hmac.new(signing_key(secret_key, f"{now:%Y%m%d}", "auto", "s3"), to_sign.encode(), hashlib.sha256).hexdigest()
    return f"{parsed.scheme}://{parsed.netloc}{path}?{canonical_query}&X-Amz-Signature={signature}"


class Store:
    """原本バケットの読み取りと、公開バケットの u/ の読み書き。"""

    def __init__(self, env=os.environ):
        self.endpoint, self.source = env["R2_ENDPOINT"], env["R2_BUCKET"]
        self.read_key = (env["R2_ACCESS_KEY_ID"], env["R2_SECRET_ACCESS_KEY"])
        self.write_key = (env["R2_WRITE_PUBLIC_ACCESS_KEY_ID"], env["R2_WRITE_PUBLIC_SECRET_ACCESS_KEY"])
        if self.source == PUBLIC_BUCKET:
            raise ValueError("原本バケットと公開バケットが同じ")
        # R2_ENDPOINT は原本バケット用で、バケット名のサブドメインやパスが付いていることがある
        parsed = urlparse(self.endpoint)
        self.public_base = f"{parsed.scheme}://{parsed.netloc.removeprefix(self.source + '.')}/{PUBLIC_BUCKET}"

    def _send(self, method: str, url: str, keys, query=None, **kwargs) -> requests.Response:
        # 署名付き URL を例外文に載せない（requests の例外は URL を含む）
        # PUT は送り直さない。時間切れに見えた1回目が、送り直しの成功→非公開→削除の後に届くと、消えない画像になる。
        # 結果が分からない物は台帳に残り、予約が切れた後の回が消す
        tries = 1 if method == "PUT" else 3
        for attempt in range(tries):
            try:
                res = requests.request(method, presign(method, url, *keys, query), timeout=TIMEOUT, **kwargs)
            except requests.RequestException as error:
                reason = type(error).__name__
            else:
                if res.status_code < 500 and res.status_code != 429:
                    return res
                reason = f"HTTP {res.status_code}"
            if attempt < tries - 1:
                time.sleep(attempt + 1)
        raise RuntimeError(f"R2 {method} に失敗: {reason}")

    def _public_url(self, key: str) -> str:
        if not key.startswith(PREFIX):
            raise ValueError("u/ の外は触らない")
        return f"{self.public_base}/{key}"

    def read(self, key: str) -> bytes | None:
        res = self._send("GET", build_r2_object_url(self.endpoint, self.source, key), self.read_key)
        if res.status_code == 404:
            return None
        if res.status_code != 200:
            raise RuntimeError(f"R2 GET に失敗: HTTP {res.status_code}")
        return res.content

    def put(self, key: str, body: bytes) -> None:
        res = self._send("PUT", self._public_url(key), self.write_key, data=body,
                         headers={"Content-Type": "image/webp", "Cache-Control": CACHE_CONTROL})
        if res.status_code != 200:
            raise RuntimeError(f"R2 PUT に失敗: HTTP {res.status_code}")

    def delete(self, key: str) -> bool:
        try:
            return self._send("DELETE", self._public_url(key), self.write_key).status_code in (200, 204, 404)
        except RuntimeError as error:
            print(f"::warning::{error}")
            return False

    def is_missing(self, key: str) -> bool:
        status = self._send("HEAD", self._public_url(key), self.write_key).status_code
        if status not in (200, 404):
            raise RuntimeError(f"R2 HEAD に失敗: HTTP {status}")
        return status == 404

    def list(self) -> list[str]:
        keys: list[str] = []
        token = None
        while True:
            query = {"list-type": "2", "prefix": PREFIX, **({"continuation-token": token} if token else {})}
            res = self._send("GET", self.public_base, self.write_key, query)
            if res.status_code != 200:
                raise RuntimeError(f"R2 一覧に失敗: HTTP {res.status_code}")
            root = ET.fromstring(res.content)
            ns = root.tag[:root.tag.index("}") + 1] if root.tag.startswith("{") else ""
            page = [node.text or "" for node in root.iter(f"{ns}Key")]
            truncated = root.findtext(f"{ns}IsTruncated")
            # 欠けた応答を「何も無い」と読むと、公開中の画像を消してしまう
            if (root.tag != f"{ns}ListBucketResult" or root.findtext(f"{ns}Name") != PUBLIC_BUCKET
                    or root.findtext(f"{ns}Prefix") != PREFIX or truncated not in ("true", "false")
                    or root.findtext(f"{ns}KeyCount") != str(len(page)) or not all(k.startswith(PREFIX) for k in page)):
                raise RuntimeError("R2 一覧の応答が不完全")
            keys += page
            if truncated == "false":
                return keys
            token = root.findtext(f"{ns}NextContinuationToken")
            if not token:
                raise RuntimeError("R2 一覧の続きが取れない")


class Ledger:
    """台帳用の関数だけを呼ぶ。"""

    def __init__(self, env=os.environ):
        self.base = env["SUPABASE_URL"].rstrip("/")
        key = env["SUPABASE_SERVICE_ROLE_KEY"]
        self.headers = {"apikey": key, "Authorization": f"Bearer {key}"}

    def __call__(self, name: str, **args):
        if not name.startswith(RPC_PREFIX):
            raise ValueError("台帳用の関数だけを呼べる")
        # ログは公開される。DB のエラー本文には行の中身が入りうるので、番号だけを出す
        try:
            res = requests.post(f"{self.base}/rest/v1/rpc/{name}", json=args, headers=self.headers, timeout=TIMEOUT)
        except requests.RequestException as error:
            raise RuntimeError(f"{name}: {type(error).__name__}") from None
        if not res.ok:
            code = re.search(r'"code"\s*:\s*"([0-9A-Z]{5,8})"', res.text)
            raise RuntimeError(f"{name}: HTTP {res.status_code} {code[1] if code else ''}".rstrip())
        return res.json() if res.content else None


def sync(rpc, store, kinds=(), ids=None, limit=0, budget=900, clock=time.monotonic) -> dict:
    deadline = clock() + budget
    result = dict(removed=0, expired=0, invalid=0, orphans=0, missing=0, copied=0, skipped=0, withdrawn=0, errors=0)

    with ThreadPoolExecutor(WORKERS) as pool:
        def remove(keys):
            return [key for key, ok in zip(keys, pool.map(store.delete, keys)) if ok]

        def sweep():
            while True:
                keys = [row["key"] for row in rpc("public_image_doomed", p_limit=PAGE)]
                if not keys:
                    return
                done = remove(keys)
                forgotten = rpc("public_image_forget", p_keys=done) if done else 0
                result["removed"] += forgotten
                # 消せない・台帳から外せない物が残ったら、同じ物を回し続けずに次の回へ
                if forgotten < len(keys):
                    result["errors"] += len(keys) - forgotten
                    return

        def copy(row, put_by):
            key, source = row["key"], row["source_key"]
            small = small_key(source)
            body = store.read(small) if small else None
            if body is None or not is_publishable_webp(body):
                rpc("public_image_fail", p_key=key)
                return "skipped"
            if clock() > put_by:
                raise RuntimeError("時間切れ")
            # put が失敗しても届いている場合がある。台帳は copying のまま残し、期限切れで撤去待ちにする
            store.put(key, body)
            return "copied" if rpc("public_image_finalize", p_key=key, p_source_key=source) else "withdrawn"

        def attempt(row, put_by):
            try:
                return copy(row, put_by)
            except Exception as error:  # 1枚の失敗で残りを止めない
                print(f"::warning::複写に失敗: {type(error).__name__}: {error}" if isinstance(error, RuntimeError)
                      else f"::warning::複写に失敗: {type(error).__name__}")
                return "errors"

        # 消すほうが先。複写の失敗に巻き込まない
        result.update(rpc("public_image_doom_invalid")[0])
        sweep()

        # 突き合わせ。先に「公開中」を控えてから一覧を取る（逆だと、途中で置かれた物を「無い」と誤る）
        live: list[str] = []
        while True:
            rows = rpc("public_image_live", p_after=live[-1] if live else "", p_limit=PAGE)
            live += [row["key"] for row in rows]
            if len(rows) < PAGE:
                break
        stored = store.list()
        for i in range(0, len(stored), PAGE):
            unknown = [row["key"] for row in rpc("public_image_unknown", p_keys=stored[i:i + PAGE])]
            done = remove(unknown)
            result["orphans"] += len(done)
            result["errors"] += len(unknown) - len(done)
        # 一覧に無いだけでは消さない。1つずつ本当に無いことを確かめる
        suspects = sorted(set(live) - set(stored))
        gone = [key for key, missing in zip(suspects, pool.map(store.is_missing, suspects)) if missing]
        for i in range(0, len(gone), PAGE):
            result["missing"] += rpc("public_image_doom_missing", p_keys=gone[i:i + PAGE])

        for kind in kinds:
            left = limit
            while left > 0 and clock() < deadline:
                put_by = clock() + PUT_BY
                rows = rpc("public_image_claim", p_kind=kind, p_limit=min(left, BATCH), p_ids=ids)
                if not rows:
                    break
                left -= len(rows)
                outcomes = list(pool.map(lambda row: attempt(row, put_by), rows))
                for outcome in outcomes:
                    result[outcome] += 1
                # 1組まるごと失敗するのは、鍵や接続の問題。続けても同じなので止める
                if all(outcome == "errors" for outcome in outcomes):
                    break
        if result["withdrawn"] or result["missing"]:
            sweep()

    result["status"] = rpc("public_image_status")[0]
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--kinds", default="none", help="置く種類（none / design / photo / design,photo）。none は掃除と点検だけ")
    parser.add_argument("--ids", default="", help="対象の ID（カンマ区切り）。空なら全部")
    parser.add_argument("--limit", type=int, default=3000, help="種類ごとに1回で置く枚数")
    args = parser.parse_args()
    kinds = [k for k in args.kinds.split(",") if k and k != "none"]
    ids = [i.strip() for i in args.ids.split(",") if i.strip()]
    if not set(kinds) <= {"design", "photo"} or not all(UUID.fullmatch(i) for i in ids):
        parser.error("--kinds か --ids が正しくない")

    result = sync(Ledger(), Store(), kinds, ids or None, args.limit)
    print(json.dumps(result, ensure_ascii=False))
    # 消し残しは非公開の写真が見え続けることを意味するので、ジョブを失敗にして気づけるようにする
    if result["errors"] or result["status"]["oldest_doomed_minutes"] >= 120:
        print("::error::公開画像の撤去か複写に失敗が残っている")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
