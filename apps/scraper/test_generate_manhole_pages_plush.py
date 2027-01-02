"""マンホール詳細の「みんなの写真」の上に出す、風景・ぬいぐるみ・雪の段。ぬいぐるみの広告は出さない。"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("generate_manhole_pages.py")
SPEC = importlib.util.spec_from_file_location("generate_manhole_pages", MODULE_PATH)
pages = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(pages)
sys.modules["poster_identity"].set_sources({}, {})

TAGS = {"plush": True, "plush_box": [0.5, 0.5, 0.9, 0.9], "lid": [0.1, 0.1, 0.5, 0.5], "crop": [0.0, 0.0, 0.75, 1.0]}


def _photo(pid, manhole_id=23, created="2026-11-01T00:00:00Z", tags=TAGS, **extra):
    return {"id": pid, "manhole_id": manhole_id, "created_at": created, "shot_at": created,
            "poster_name": "投稿者A", "poster_public_id": "pub-1", "ai_tags": tags, **extra}


def _group(*photos, total=None):
    return {"total": total, "photos": list(photos)}


def _html(groups, photo=None) -> str:
    return pages.generate_html(
        manhole={"id": "23", "prefecture": "神奈川県", "city": "横浜市", "address": "神奈川県横浜市",
                 "lat": 35.45, "lng": 139.63, "pokemons": ["ピカチュウ"], "titles": [], "tags": []},
        photo=photo, pokemon_meta={}, nearby=[], same_pref=[], pref_total=0,
        same_pokemon=[], id_to_image_url={}, ja_to_slug={"ピカチュウ": "pikachu"}, photo_groups=groups,
    )


def _hero(gallery_ids, public_photo_count=None) -> dict:
    url = f"{pages.BASE_URL}manhole/image/23_latest.jpeg"
    return {"photo_id": "hero", "url": url, "original_url": url, "public_photo_count": public_photo_count,
            "gallery_local": [{"photo_id": i, "url": f"{pages.BASE_URL}manhole/image/23_{i}.webp"} for i in gallery_ids]}


class PhotoGroupSectionTests(unittest.TestCase):
    def test_no_photos_no_section(self):
        for groups in (None, {}, {"snow": _group()}):
            html = _html(groups)
            self.assertNotIn("photo-group", html)

    def test_order_heading_counts_and_credit(self):
        html = _html({"snow": _group(_photo("s1"), total=1), "plush": _group(_photo("p1")),
                      "landscape": _group(_photo("l1"), _photo("l2"), total=9)})
        self.assertIn("<h2>風景・ぬいぐるみ・雪の写真</h2>", html)
        order = [html.index(f"data-group='{k}'") for k in ("landscape", "plush", "snow")]
        self.assertEqual(order, sorted(order))
        self.assertIn("<h3>風景 <small>9枚</small></h3>", html)
        self.assertIn("<h3>ぬいぐるみ</h3>", html)  # 本当の枚数が分からないときは書かない
        self.assertIn("photo-group--2", html)
        self.assertIn("https://pokefuta.com/api/photo/p1?size=small", html)
        self.assertIn("投稿者A", html)
        for key in ("landscape", "plush", "snow"):
            self.assertIn(f"href='/gallery/{key}/'", html)
        self.assertNotIn("rakuten_books", html)

    def test_absent_group_is_not_mentioned(self):
        html = _html({"plush": _group(_photo("p1"))})
        self.assertIn("<h2>ぬいぐるみの写真</h2>", html)
        self.assertNotIn("/gallery/snow/", html)
        self.assertNotIn("<h3>ぬいぐるみ", html)  # 見出しは1回だけ

    def test_caps_at_limit(self):
        photos = [_photo(f"p{i}") for i in range(pages.PHOTO_GROUP_LIMIT + 2)]
        self.assertEqual(_html({"plush": _group(*photos)}).count("<li class='photo-group-item'>"), pages.PHOTO_GROUP_LIMIT)

    def test_grouped_photos_leave_the_gallery_and_hero_is_not_repeated(self):
        html = _html(
            {"landscape": _group(_photo("hero"), _photo("g1"), _photo("x", is_landscape=True), total=3)},
            _hero(["g1", "g2"], public_photo_count=3),
        )
        self.assertNotIn("api/photo/hero", html)
        self.assertIn("<h2>風景の写真 <small>2枚</small></h2>", html)
        self.assertNotIn("23_g1.webp", html)
        self.assertIn("23_g2.webp", html)
        self.assertLess(html.index("class='section-card photo-groups'"), html.index("<h2>みんなの写真</h2>"))
        # hero・g1・g2 の3枚は出ている（「周辺の風景」の x は枚数に入らない）ので「全 N 枚」と言わない
        self.assertIn("すべての写真を見る", html)

    def test_studio_link_stays_when_every_thumbnail_moved_up(self):
        groups = {"landscape": _group(_photo("g1"))}
        html = _html(groups, _hero(["g1"], public_photo_count=20))
        self.assertIn("写真館で全 20 枚を見る", html)
        self.assertNotIn("<div class='gallery-grid'>", html)
        # 全部出ているなら空の「みんなの写真」は出さない
        self.assertNotIn("<h2>みんなの写真</h2>", _html(groups, _hero(["g1"], public_photo_count=2)))


class LoadPhotoGroupsTests(unittest.TestCase):
    def _load(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.json"
            path.write_text(text, encoding="utf-8")
            return pages.load_manhole_photo_groups(path)

    def test_by_manhole(self):
        got = self._load(json.dumps({"by_manhole": {
            "23": {"snow": {"total": 7, "photos": [{"id": "s"}, "junk"]}, "plush": "junk"}, "5": None}}))
        self.assertEqual(got, {"23": {"snow": {"total": 7, "photos": [{"id": "s"}]}}})

    def test_old_file_without_by_manhole(self):
        got = self._load(json.dumps({
            "features": {
                "plush": {"photos": [_photo("a", created="2026-01-01T00:00:00Z"), _photo("b", manhole_id=5)]},
                "landscape": {"photos": [_photo("a"), _photo("l"), "junk"]},
            },
            "plush_pokemon": {"photos": [_photo("a"), _photo("c", created="2026-02-01T00:00:00Z"),
                                         _photo("x", tags={**TAGS, "plush": False}), {"id": "y"}, "junk"]},
        }))
        self.assertEqual({p["id"] for p in got["23"]["plush"]["photos"]}, {"a", "c"})
        self.assertEqual([p["id"] for p in got["23"]["landscape"]["photos"]], ["l"])
        self.assertIsNone(got["23"]["plush"]["total"])
        self.assertEqual(list(got["5"]), ["plush"])

    def test_unreadable(self):
        self.assertEqual(self._load("{broken"), {})
        self.assertEqual(self._load("[]"), {})
        self.assertEqual(pages.load_manhole_photo_groups(Path("/nonexistent.json")), {})


if __name__ == "__main__":
    unittest.main()
