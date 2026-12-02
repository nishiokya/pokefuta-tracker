"""マンホール詳細の「ぬいぐるみと一緒に撮った写真」の段と、蓋のポケモンのぬいぐるみの広告（楽天ブックス）。"""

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


def _photo(pid, manhole_id=23, created="2026-11-01T00:00:00Z", tags=TAGS):
    return {"id": pid, "manhole_id": manhole_id, "created_at": created, "shot_at": created,
            "poster_name": "投稿者A", "poster_public_id": "pub-1", "ai_tags": tags}


def _manhole(pokemons=("ピカチュウ",)) -> dict:
    return {"id": "23", "prefecture": "神奈川県", "city": "横浜市", "address": "神奈川県横浜市",
            "lat": 35.45, "lng": 139.63, "pokemons": list(pokemons), "titles": [], "tags": []}


def _html(photos, pokemons=("ピカチュウ",), links=None) -> str:
    return pages.generate_html(
        manhole=_manhole(pokemons), photo=None, pokemon_meta={}, nearby=[], same_pref=[], pref_total=0,
        same_pokemon=[], id_to_image_url={},
        ja_to_slug={"ピカチュウ": "pikachu", "イーブイ": "eevee", "ヤドン": "slowpoke"},
        plush_photos=photos,
        plush_links={"pikachu": "ポケモン ピカチュウ ぬいぐるみ", "eevee": "ポケモン イーブイ ぬいぐるみ"} if links is None else links,
    )


def _section(html: str) -> str:
    s = html[html.index("<section class='section-card plush-photos'>"):]
    return s[:s.index("</section>")]


class PlushSectionTests(unittest.TestCase):
    def test_no_photos_no_section_and_no_plush_ad(self):
        html = _html([])
        self.assertNotIn("plush-photos", html)
        self.assertNotIn("広告・楽天ブックス", html)

    def test_section_order_photos_ad_note(self):
        html = _html([_photo("p1")])
        sec = _section(html)
        self.assertIn("ぬいぐるみと一緒に撮った写真", sec)
        self.assertIn("https://pokefuta.com/api/photo/p1?size=small", sec)
        self.assertLess(sec.index("plush-photo-list"), sec.index('<aside class="rakuten-affiliate rakuten-affiliate--plush"'))
        self.assertLess(sec.index('<aside class="rakuten-affiliate rakuten-affiliate--plush"'), sec.index("plush-photo-note"))
        self.assertIn("ピカチュウと一緒にポケふためぐりに", sec)
        self.assertIn('data-track="pokemon_affiliate_click" data-surface="manhole" data-destination="rakuten_books"', sec)
        self.assertIn("href='/gallery/plush/'", sec)
        # 「みんなの写真」の後ろ（このテストの蓋は写真が無いので段の位置はテンプレートで見る）
        for leak in ("投稿者A", "pub-1"):
            self.assertNotIn(leak, html)

    def test_ad_only_for_listed_pokemon_and_at_most_two(self):
        sec = _section(_html([_photo("p1")], pokemons=("ヤドン", "イーブイ", "ピカチュウ")))
        self.assertNotIn("ヤドンのぬいぐるみ", sec)  # 広告の一覧に無い
        self.assertIn("イーブイと一緒にポケふためぐりに", sec)
        self.assertEqual(sec.count("のぬいぐるみを探す"), 2)
        self.assertNotIn("rakuten-affiliate", _section(_html([_photo("p1")], links={})))

    def test_caps_at_limit(self):
        photos = [_photo(f"p{i}") for i in range(pages.PLUSH_PHOTO_LIMIT + 2)]
        self.assertEqual(_html(photos).count("<li class='plush-photo-card'>"), pages.PLUSH_PHOTO_LIMIT)


class LoadPlushPhotosTests(unittest.TestCase):
    def test_union_dedup_newest_first(self):
        payload = {
            "features": {"plush": {"photos": [_photo("a", created="2026-01-01T00:00:00Z"), _photo("b", manhole_id=5)]}},
            "plush_pokemon": {"photos": [_photo("a"), _photo("c", created="2026-02-01T00:00:00Z"),
                                         _photo("x", tags={**TAGS, "plush": False}), {"id": "y"}, "junk"]},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            got = pages.load_manhole_plush_photos(path)
            self.assertEqual([p["id"] for p in got["23"]], ["c", "a"])
            self.assertEqual([p["id"] for p in got["5"]], ["b"])
            path.write_text("{broken", encoding="utf-8")
            self.assertEqual(pages.load_manhole_plush_photos(path), {})
        self.assertEqual(pages.load_manhole_plush_photos(Path("/nonexistent.json")), {})

    def test_template_puts_section_after_gallery(self):
        import inspect
        src = inspect.getsource(pages.generate_html)
        self.assertLess(src.index("{gallery_html}"), src.index("{plush_html}"))


if __name__ == "__main__":
    unittest.main()
