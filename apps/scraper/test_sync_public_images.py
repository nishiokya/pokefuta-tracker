"""sync_public_images のテスト。台帳の SQL そのものは写真館の verify:public-image-copy が見る。"""

import struct
import unittest
from unittest import mock

from apps.scraper import sync_public_images as spi


def chunk(name: bytes, size: int = 4) -> bytes:
    return name + struct.pack("<I", size) + bytes(size + size % 2)


def webp(*chunks: bytes) -> bytes:
    return b"RIFF\0\0\0\0WEBP" + b"".join(chunks)


GOOD = webp(chunk(b"VP8 ", 32))


class Fake:
    """台帳と公開バケットの最小の模型。順番と後始末だけを見る。"""

    def __init__(self, **sources):
        self.sources = sources  # id -> {"public": bool, "body": bytes | None}
        self.rows, self.bucket, self.failed, self.seq = {}, {}, set(), 0
        self.before_put = self.after_put = lambda row: None
        self.refuse_delete = self.blind = False

    def __call__(self, name, **a):
        return getattr(self, name)(**a)

    def public_image_doom_invalid(self):
        expired = [r for r in self.rows.values() if r["state"] == "expired"]
        for row in expired:
            row.update(state="doomed", ready=True)
        return [{"expired": len(expired), "invalid": 0}]

    def public_image_doomed(self, p_limit):
        return [{"key": k} for k, r in self.rows.items() if r["state"] == "doomed" and r["ready"]][:p_limit]

    def public_image_forget(self, p_keys):
        return len([self.rows.pop(k) for k in p_keys])

    def public_image_claim(self, p_kind, p_limit, p_ids):
        busy = {r["id"] for r in self.rows.values() if r["state"] != "doomed"} | self.failed
        out = []
        for sid in [s for s, v in self.sources.items() if v["public"] and s not in busy][:p_limit]:
            self.seq += 1
            self.rows[f"u/{self.seq:04}.webp"] = dict(id=sid, state="copying", ready=False)
            out.append({"key": f"u/{self.seq:04}.webp", "source_key": f"photos/original/{sid}.jpg"})
        return out

    def public_image_finalize(self, p_key, p_source_key):
        row = self.rows[p_key]
        ok = row["state"] == "copying" and self.sources[row["id"]]["public"]
        row.update(state="live" if ok else "doomed", ready=True)
        return ok

    def public_image_fail(self, p_key):
        self.failed.add(self.rows.pop(p_key)["id"])

    def public_image_unknown(self, p_keys):
        return [{"key": k} for k in p_keys if k not in self.rows]

    def public_image_live(self, p_after, p_limit):
        return [{"key": k} for k in sorted(self.rows) if self.rows[k]["state"] == "live" and k > p_after][:p_limit]

    def public_image_doom_missing(self, p_keys):
        for key in p_keys:
            self.rows[key].update(state="doomed", ready=True)
        return len(p_keys)

    def public_image_status(self):
        return [{"live": sum(r["state"] == "live" for r in self.rows.values()), "oldest_doomed_minutes": 0}]

    def read(self, key):
        return self.sources[key.removeprefix("photos/small/").removesuffix(".webp")].get("body", GOOD)

    def put(self, key, body):
        assert key in self.rows, "台帳に書く前に置いた"
        self.before_put(self.rows[key])
        self.bucket[key] = body
        self.after_put(self.rows[key])

    def delete(self, key):
        if not self.refuse_delete:
            self.bucket.pop(key, None)
        return not self.refuse_delete

    def list(self):
        return [] if self.blind else list(self.bucket)

    def is_missing(self, key):
        return key not in self.bucket

    def run(self, *kinds, limit=100):
        with mock.patch("builtins.print"):
            return spi.sync(self, self, kinds, None, limit)


class SyncTest(unittest.TestCase):
    def test_copies_nothing_unless_asked(self):
        f = Fake(a={"public": True})
        f.run()
        self.assertEqual(f.bucket, {})

    def test_copies_only_public_and_only_once(self):
        f = Fake(a={"public": True}, b={"public": False})
        self.assertEqual(f.run("photo")["copied"], 1)
        self.assertEqual(f.run("photo")["copied"], 0)
        self.assertEqual(len(f.bucket), 1)

    def test_unpublished_while_copying_is_removed_in_the_same_run(self):
        f = Fake(a={"public": True})
        f.before_put = lambda row: f.sources[row["id"]].update(public=False)
        r = f.run("photo")
        self.assertEqual((r["copied"], r["withdrawn"], r["removed"]), (0, 1, 1))
        self.assertEqual((f.bucket, f.rows), ({}, {}))

    def test_crash_after_put_stays_in_the_ledger_and_is_removed_later(self):
        f = Fake(a={"public": True})
        f.after_put = mock.Mock(side_effect=RuntimeError("crash"))
        self.assertEqual(f.run("photo")["errors"], 1)
        self.assertEqual((len(f.bucket), len(f.rows)), (1, 1))
        for row in f.rows.values():
            row["state"] = "expired"
        r = f.run()
        self.assertEqual((r["expired"], r["removed"], f.bucket), (1, 1, {}))

    def test_failed_delete_is_reported_and_retried(self):
        f = Fake(a={"public": True})
        f.run("photo")
        for row in f.rows.values():
            row["state"] = "doomed"
        f.refuse_delete = True
        r = f.run()
        self.assertEqual((r["removed"], r["errors"], len(f.rows)), (0, 1, 1))
        f.refuse_delete = False
        self.assertEqual((f.run()["removed"], f.bucket), (1, {}))

    def test_audit_removes_strays_and_recreates_missing(self):
        f = Fake(a={"public": True}, b={"public": True})
        f.run("photo")
        f.bucket.pop(next(iter(f.bucket)))
        f.bucket["u/stray.webp"] = GOOD
        r = f.run("photo")
        self.assertEqual((r["orphans"], r["missing"], r["errors"]), (1, 1, 0))
        self.assertNotIn("u/stray.webp", f.bucket)
        self.assertEqual((f.run("photo")["status"]["live"], len(f.bucket)), (2, 2))

    def test_images_are_kept_when_the_listing_is_wrongly_empty(self):
        f = Fake(a={"public": True}, b={"public": True})
        f.run("photo")
        f.blind = True
        r = f.run()
        self.assertEqual((r["missing"], r["removed"], len(f.bucket)), (0, 0, 2))

    def test_does_not_put_after_the_reservation_is_old(self):
        f = Fake(a={"public": True})
        now = iter([0, 0, 0] + [spi.PUT_BY + 1] * 9)
        with mock.patch("builtins.print"):
            r = spi.sync(f, f, ("photo",), None, 1, clock=lambda: next(now))
        self.assertEqual((r["errors"], f.bucket), (1, {}))

    def test_stray_that_cannot_be_deleted_is_an_error(self):
        f = Fake()
        f.bucket["u/stray.webp"] = GOOD
        f.refuse_delete = True
        self.assertEqual(f.run()["errors"], 1)

    def test_skips_missing_non_webp_and_exif(self):
        f = Fake(none={"public": True, "body": None}, jpeg={"public": True, "body": b"\xff" * 64},
                 exif={"public": True, "body": webp(chunk(b"VP8X", 10), chunk(b"VP8 ", 32), chunk(b"EXIF", 8))})
        self.assertEqual((f.run("photo")["skipped"], f.bucket), (3, {}))

    def test_stops_when_everything_fails(self):
        f = Fake(**{f"p{i}": {"public": True} for i in range(200)})
        f.after_put = mock.Mock(side_effect=RuntimeError("down"))
        self.assertEqual(f.run("photo", limit=200)["errors"], spi.BATCH)


ENV = {
    "R2_ENDPOINT": "https://image.acc.r2.example/image", "R2_BUCKET": "image", "R2_ACCESS_KEY_ID": "r",
    "R2_SECRET_ACCESS_KEY": "rs", "R2_WRITE_PUBLIC_ACCESS_KEY_ID": "w", "R2_WRITE_PUBLIC_SECRET_ACCESS_KEY": "ws",
    "SUPABASE_URL": "https://db.example", "SUPABASE_SERVICE_ROLE_KEY": "k",
}


class BoundaryTest(unittest.TestCase):
    def test_small_key(self):
        self.assertEqual(spi.small_key("photos/original/2026/01/a.jpg"), "photos/small/2026/01/a.webp")
        self.assertEqual(spi.small_key("photos/design/original/2026/01/a.png"), "photos/design/small/2026/01/a.webp")
        self.assertIsNone(spi.small_key("photos/context/original/a.jpg"))

    def test_store_touches_only_its_prefix(self):
        store = spi.Store(ENV)
        self.assertEqual(store.public_base, "https://acc.r2.example/pokefuta-public-images")
        for call in (lambda: store.put("manhole/image/1.webp", GOOD), lambda: store.delete("manhole/image/1.webp")):
            with self.assertRaises(ValueError):
                call()
        with self.assertRaises(ValueError):
            spi.Store({**ENV, "R2_BUCKET": spi.PUBLIC_BUCKET})

    def test_ledger_calls_only_its_functions(self):
        with self.assertRaises(ValueError):
            spi.Ledger(ENV)("get_site_counts")

    def test_incomplete_listing_is_refused(self):
        ok = ("<ListBucketResult><Name>pokefuta-public-images</Name><Prefix>u/</Prefix><KeyCount>1</KeyCount>"
              "<IsTruncated>false</IsTruncated><Contents><Key>u/a.webp</Key></Contents></ListBucketResult>")
        store = spi.Store(ENV)

        def listing(xml):
            with mock.patch.object(store, "_send", return_value=mock.Mock(status_code=200, content=xml.encode())):
                return store.list()

        self.assertEqual(listing(ok), ["u/a.webp"])
        for broken in ("<ListBucketResult/>", ok.replace("<IsTruncated>false</IsTruncated>", ""),
                       ok.replace("<Contents><Key>u/a.webp</Key></Contents>", ""), ok.replace("images</Name>", "x</Name>"),
                       ok.replace("ListBucketResult", "Other")):
            with self.assertRaises(RuntimeError):
                listing(broken)

    def test_db_errors_show_only_the_code(self):
        res = mock.Mock(ok=False, status_code=400, text='{"code":"23505","details":"Key (x)=(photos/original/secret.jpg)"}')
        with mock.patch.object(spi.requests, "post", return_value=res):
            with self.assertRaises(RuntimeError) as caught:
                spi.Ledger(ENV)("public_image_status")
        self.assertEqual(str(caught.exception), "public_image_status: HTTP 400 23505")

    def test_put_is_never_resent(self):
        for failure in ({"side_effect": spi.requests.Timeout()}, {"return_value": mock.Mock(status_code=503)}):
            with mock.patch.object(spi.requests, "request", **failure) as sent, mock.patch.object(spi.time, "sleep"):
                with self.assertRaises(RuntimeError):
                    spi.Store(ENV).put("u/a.webp", GOOD)
                self.assertEqual(sent.call_count, 1)
                with self.assertRaises(RuntimeError):
                    spi.Store(ENV).read("photos/small/a.webp")
                self.assertEqual(sent.call_count, 4)

    def test_errors_do_not_contain_signed_urls(self):
        error = spi.requests.ConnectionError("https://x/?X-Amz-Signature=secret")
        with mock.patch.object(spi.requests, "request", side_effect=error), mock.patch.object(spi.time, "sleep"):
            with self.assertRaises(RuntimeError) as caught:
                spi.Store(ENV).read("photos/small/a.webp")
        self.assertNotIn("Signature", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
