"""Unit tests for export_latest_manhole_photos (network-free).

Run: python3 tools/test_export_latest_manhole_photos.py
"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

MODULE_PATH = Path(__file__).with_name("export_latest_manhole_photos.py")
SPEC = importlib.util.spec_from_file_location("export_latest_manhole_photos", MODULE_PATH)
export = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(export)


def _photo(
    photo_id: str,
    shot_at: str | None = None,
    created_at: str = "2026-01-01T00:00:00Z",
    is_public: bool = True,
    user_id: str = "user-1",
) -> dict:
    return {
        "id": photo_id,
        "manhole_id": 1,
        "storage_key": f"photos/{photo_id}.jpeg",
        "content_type": "image/jpeg",
        "created_at": created_at,
        "visit": {
            "shot_at": shot_at,
            "is_public": is_public,
            "user_id": user_id,
            "comment": None,
        },
    }


def _scored(photo_id: str, score, shot_at=None, eligible=True, scene=None, lid_fits=None, crop=None, rep=None) -> dict:
    tags = {"model": "scene_attrs/1"}
    if scene:
        tags["scene"] = scene
    if lid_fits is not None:
        tags["lid_fits"] = lid_fits
    if crop is not None:
        tags["crop"] = crop
    if rep is not None:
        tags["rep_score"] = rep
    return {**_photo(photo_id, shot_at=shot_at), "quality_score": score,
            "quality_eligible": eligible if score is not None else None, "ai_tags": tags}


class PhotoRankTest(unittest.TestCase):
    def test_score_order_beats_newer_photos(self):
        photos = [
            _scored("new-low", 0.5, shot_at="2026-09-01T00:00:00Z"),
            _scored("old-high", 0.9, shot_at="2026-01-01T00:00:00Z"),
        ]
        self.assertEqual([p["id"] for p in export.select_gallery_photos(photos, 5)], ["old-high", "new-low"])

    def test_centered_lid_that_fits_comes_first_among_scored(self):
        photos = [
            _scored("wide", 0.84, scene="wide_context", lid_fits=True),
            _scored("closeup", 0.83, scene="centered_clean", lid_fits=False),
            _scored("centered", 0.82, scene="centered_clean", lid_fits=True),
        ]
        self.assertEqual([p["id"] for p in export.select_gallery_photos(photos, 5)], ["centered", "wide", "closeup"])

    def test_rep_score_orders_when_every_scored_candidate_has_one(self):
        photos = [
            _scored("best-quality", 0.95, scene="centered_clean", lid_fits=True, rep=3),
            _scored("best-rep", 0.7, scene="wide_context", lid_fits=True, rep=9),
            _scored("high-rep-not-fitting", 0.9, scene="centered_clean", lid_fits=False, rep=20),
            _scored("unscored", None, shot_at="2026-09-01T00:00:00Z"),
            _scored("ineligible", 0.99, eligible=False, lid_fits=True, rep=50),
        ]
        self.assertEqual([p["id"] for p in export.select_gallery_photos(photos, 5)],
                         ["best-rep", "best-quality", "high-rep-not-fitting", "unscored", "ineligible"])

    def test_previous_order_while_any_scored_candidate_lacks_rep_score(self):
        photos = [
            _scored("best-rep", 0.7, scene="wide_context", lid_fits=True, rep=9),
            _scored("centered", 0.6, scene="centered_clean", lid_fits=True),
        ]
        self.assertEqual([p["id"] for p in export.select_gallery_photos(photos, 5)], ["centered", "best-rep"])

    def test_rep_score_tie_falls_back_to_quality_like_the_photo_site(self):
        photos = [
            _scored("new-low", 0.2, shot_at="2026-09-01T00:00:00Z", lid_fits=True, rep=5),
            _scored("old-high", 0.95, shot_at="2026-01-01T00:00:00Z", lid_fits=True, rep=5),
        ]
        self.assertEqual([p["id"] for p in export.select_gallery_photos(photos, 5)], ["old-high", "new-low"])

    def test_nan_quality_counts_as_unscored_and_does_not_block_rep_score(self):
        photos = [
            _scored("low-rep", 0.9, lid_fits=True, rep=1),
            _scored("high-rep", 0.5, lid_fits=True, rep=8),
            _scored("nan", float("nan")),
        ]
        self.assertEqual([p["id"] for p in export.select_gallery_photos(photos, 5)], ["high-rep", "low-rep", "nan"])

    def test_tiers_scored_then_unscored_then_ineligible(self):
        photos = [
            _scored("ineligible", 0.95, eligible=False, scene="centered_clean", lid_fits=True),
            _scored("unscored", None, shot_at="2026-09-01T00:00:00Z"),
            _scored("scored", 0.3),
        ]
        self.assertEqual([p["id"] for p in export.select_gallery_photos(photos, 5)], ["scored", "unscored", "ineligible"])

    def test_unscored_photos_fall_back_to_newest_first(self):
        photos = [_photo("old", shot_at="2026-01-01T00:00:00Z"), _photo("new", shot_at="2026-03-01T00:00:00Z")]
        self.assertEqual([p["id"] for p in export.select_gallery_photos(photos, 5)], ["new", "old"])

    def test_lid_is_exported_on_the_representative(self):
        base = "https://images.example.com"
        photo = _scored("ok", 0.5, crop=[0.05, 0, 0.8, 1])
        photo["ai_tags"]["lid"] = [0.2, 0.25, 0.7, 0.75]
        self.assertEqual(export.to_photo_entry(photo, base, {})["lid"], [0.2, 0.25, 0.7, 0.75])
        photo["ai_tags"]["lid"] = [0.7, 0.25, 0.2, 0.75]
        self.assertIsNone(export.to_photo_entry(photo, base, {})["lid"])

    def test_crop_is_exported_only_when_well_formed(self):
        base = "https://images.example.com"
        ok = _scored("ok", 0.5, crop=[0.05, 0, 0.8, 1])
        self.assertEqual(export.to_gallery_entry(ok, base, {})["crop"], [0.05, 0.0, 0.8, 1.0])
        self.assertEqual(export.to_photo_entry(ok, base, {})["crop"], [0.05, 0.0, 0.8, 1.0])
        for bad in ([0, 0, 1], [0.5, 0, 0.5, 1], [0, 0, 1.2, 1], ["0", 0, 0.75, 1], {"x": 0}):
            self.assertIsNone(export.to_gallery_entry(_scored("bad", 0.5, crop=bad), base, {})["crop"], bad)


class SelectGalleryPhotosTest(unittest.TestCase):
    def test_landscape_override_cannot_replace_a_lid(self):
        scenery = {**_photo("scenery", shot_at="2026-09-29T00:00:00Z"), "is_landscape": True}
        lid = _photo("lid")
        result = export.select_gallery_photos([scenery, lid], 5, "scenery")
        self.assertEqual([p["id"] for p in result], ["lid"])
        self.assertEqual(export.select_gallery_photos([scenery], 5, "scenery"), [])

    def test_newest_first_by_shot_at(self):
        photos = [
            _photo("old", shot_at="2026-01-01T00:00:00Z"),
            _photo("new", shot_at="2026-03-01T00:00:00Z"),
            _photo("mid", shot_at="2026-02-01T00:00:00Z"),
        ]
        result = export.select_gallery_photos(photos, 5)
        self.assertEqual([p["id"] for p in result], ["new", "mid", "old"])

    def test_shot_at_takes_priority_over_created_at(self):
        photos = [
            _photo("no-shot", shot_at=None, created_at="2026-05-01T00:00:00Z"),
            _photo("shot", shot_at="2026-06-01T00:00:00Z", created_at="2026-01-01T00:00:00Z"),
        ]
        result = export.select_gallery_photos(photos, 5)
        self.assertEqual([p["id"] for p in result], ["shot", "no-shot"])

    def test_limit_is_applied(self):
        photos = [_photo(f"p{i}", shot_at=f"2026-01-0{i}T00:00:00Z") for i in range(1, 8)]
        result = export.select_gallery_photos(photos, 5)
        self.assertEqual(len(result), 5)
        self.assertEqual(result[0]["id"], "p7")

    def test_private_photos_are_excluded(self):
        photos = [
            _photo("public", shot_at="2026-01-01T00:00:00Z"),
            _photo("private", shot_at="2026-02-01T00:00:00Z", is_public=False),
        ]
        result = export.select_gallery_photos(photos, 5)
        self.assertEqual([p["id"] for p in result], ["public"])

    def test_representative_is_first_gallery_entry(self):
        # The newest public photo (= representative in the default run)
        # must open the gallery.
        photos = [
            _photo("rep", shot_at="2026-03-01T00:00:00Z"),
            _photo("other", shot_at="2026-01-01T00:00:00Z"),
        ]
        newest = sorted(photos, key=export.photo_sort_date, reverse=True)[0]
        result = export.select_gallery_photos(photos, 5)
        self.assertEqual(result[0]["id"], newest["id"])
        self.assertEqual(result[0]["id"], "rep")

    def test_featured_photo_is_first_even_when_older(self):
        photos = [
            _photo("new", shot_at="2026-03-01T00:00:00Z"),
            _photo("featured", shot_at="2026-01-01T00:00:00Z"),
            _photo("mid", shot_at="2026-02-01T00:00:00Z"),
        ]
        result = export.select_gallery_photos(
            photos,
            2,
            featured_photo_id="featured",
        )
        self.assertEqual([p["id"] for p in result], ["featured", "new"])

    def test_private_featured_photo_falls_back_to_latest_public(self):
        photos = [
            _photo("public", shot_at="2026-01-01T00:00:00Z"),
            _photo("private", shot_at="2026-03-01T00:00:00Z", is_public=False),
        ]
        result = export.select_gallery_photos(
            photos,
            5,
            featured_photo_id="private",
        )
        self.assertEqual([p["id"] for p in result], ["public"])

    def test_empty_input(self):
        self.assertEqual(export.select_gallery_photos([], 5), [])

    def test_visit_as_list_is_normalized(self):
        photo = _photo("listy", shot_at="2026-01-01T00:00:00Z")
        photo["visit"] = [photo["visit"]]
        result = export.select_gallery_photos([photo], 5)
        self.assertEqual([p["id"] for p in result], ["listy"])


class FeaturedPhotoOverridesTest(unittest.TestCase):
    def test_loads_string_and_numeric_manhole_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "featured.json"
            path.write_text(json.dumps({"12": "photo-a", 34: "photo-b"}))
            self.assertEqual(
                export.load_featured_photo_overrides(str(path)),
                {"12": "photo-a", "34": "photo-b"},
            )

    def test_missing_file_means_no_overrides(self):
        self.assertEqual(
            export.load_featured_photo_overrides("/missing/featured.json"),
            {},
        )

    def test_rejects_invalid_manhole_id(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "featured.json"
            path.write_text(json.dumps({"not-a-manhole": "photo-a"}))
            with self.assertRaises(ValueError):
                export.load_featured_photo_overrides(str(path))


class BuildPayloadFeaturedPhotoTest(unittest.TestCase):
    @mock.patch.object(export, "fetch_manhole_comments_by_display_name", return_value={})
    @mock.patch.object(export, "fetch_user_info", return_value={})
    @mock.patch.object(export, "get_effective_r2_public_base_url", return_value="https://images.example")
    def test_landscape_only_location_does_not_count_as_photographed(self, *_mocks):
        for include_private in [False, True]:
            for gallery_limit in [0, 5]:
                photos = [{**_photo("scenery"), "is_landscape": True}]
                with mock.patch.object(export, "iter_photos", return_value=iter(photos)):
                    payload = export.build_payload(
                        include_private, 100, 10, "tako", gallery_limit, {"1": "scenery"}
                    )
                self.assertEqual(payload["count"], 0)
                self.assertEqual(payload["photos"], {})

    @mock.patch.object(export, "fetch_manhole_comments_by_display_name", return_value={})
    @mock.patch.object(export, "fetch_user_info", return_value={})
    @mock.patch.object(export, "get_effective_r2_public_base_url", return_value="https://images.example")
    def test_representative_does_not_depend_on_gallery_limit(self, *_mocks):
        # 公開の候補はそろって rep_score あり、非公開の候補には無い（--include-private）
        photos = [
            _scored("public-high-quality", 0.95, lid_fits=True, rep=1),
            _scored("public-best-rep", 0.6, lid_fits=True, rep=9),
            {**_scored("private", 0.99, lid_fits=True), "visit": {**_photo("p", is_public=False)["visit"]}},
        ]
        for gallery_limit in [0, 5]:
            with mock.patch.object(export, "iter_photos", return_value=iter([dict(p) for p in photos])):
                payload = export.build_payload(True, 100, 10, "tako", gallery_limit, {})
            self.assertEqual(payload["photos"]["1"]["photo_id"], "public-best-rep", gallery_limit)

    @mock.patch.object(export, "fetch_manhole_comments_by_display_name", return_value={})
    @mock.patch.object(export, "fetch_user_info", return_value={})
    @mock.patch.object(export, "get_effective_r2_public_base_url", return_value="https://images.example")
    def test_representative_needs_shot_location(self, *_mocks):
        # 位置の無い投稿は距離で確かめていない（別の蓋の写真のことがある）ので、点が高くても代表にしない
        def located(photo):
            return {**photo, "visit": {**photo["visit"], "shot_location": "0101000020E6100000"}}
        photos = [
            _scored("no-location-best", 0.9, lid_fits=True, rep=9),
            located(_scored("located", 0.6, lid_fits=True, rep=5)),
            _scored("no-location-low", 0.5, lid_fits=True, rep=1),
        ]
        for gallery_limit in [0, 5]:
            with mock.patch.object(export, "iter_photos", return_value=iter([dict(p) for p in photos])):
                payload = export.build_payload(False, 100, 10, "tako", gallery_limit, {})
            entry = payload["photos"]["1"]
            self.assertEqual(entry["photo_id"], "located", gallery_limit)
            self.assertEqual(entry["representative_source"], "score")
            if gallery_limit:
                # 代表をギャラリーの先頭に置き、残りは今までの並び
                self.assertEqual([g["photo_id"] for g in entry["gallery"]],
                                 ["located", "no-location-best", "no-location-low"])

    @mock.patch.object(export, "fetch_manhole_comments_by_display_name", return_value={})
    @mock.patch.object(export, "fetch_user_info", return_value={})
    @mock.patch.object(export, "get_effective_r2_public_base_url", return_value="https://images.example")
    def test_representative_falls_back_when_no_photo_has_location(self, *_mocks):
        photos = [
            _scored("low", 0.5, lid_fits=True, rep=1),
            _scored("best", 0.9, lid_fits=True, rep=9),
        ]
        with mock.patch.object(export, "iter_photos", return_value=iter(photos)):
            payload = export.build_payload(False, 100, 10, "tako", 5, {})
        self.assertEqual(payload["photos"]["1"]["photo_id"], "best")

    @mock.patch.object(export, "fetch_manhole_comments_by_display_name", return_value={})
    @mock.patch.object(export, "fetch_user_info", return_value={})
    @mock.patch.object(export, "get_effective_r2_public_base_url", return_value="https://images.example")
    def test_curated_photo_wins_over_location(self, *_mocks):
        photos = [
            {**_photo("located", shot_at="2026-03-01T00:00:00Z"),
             "visit": {**_photo("x")["visit"], "shot_location": "0101000020E6100000"}},
            _photo("featured", shot_at="2026-01-01T00:00:00Z"),
        ]
        with mock.patch.object(export, "iter_photos", return_value=iter(photos)):
            payload = export.build_payload(False, 100, 10, "tako", 5, {"1": "featured"})
        entry = payload["photos"]["1"]
        self.assertEqual(entry["photo_id"], "featured")
        self.assertEqual(entry["representative_source"], "curated")

    def test_query_reads_shot_location(self):
        for include_private in [False, True]:
            with mock.patch.object(export, "iter_supabase_rows", return_value=iter([])) as rows:
                list(export.iter_photos(include_private, 100, 10))
            self.assertIn("shot_location", rows.call_args.args[1]["select"])

    def test_query_reads_landscapes_too(self):
        with mock.patch.object(export, "iter_supabase_rows", return_value=iter([])) as rows:
            list(export.iter_photos(False, 100, 10))
        query = rows.call_args.args[1]
        # 風景の写真も全部読む（/gallery/landscape/ に入る。蓋の代表・ギャラリーからは build_payloads が外す）
        self.assertNotIn("is_landscape", query)
        self.assertNotIn("or", query)
        self.assertEqual(query["visit.is_public"], "eq.true")
        self.assertIn("is_landscape", query["select"])
        self.assertIn("visit!inner(shot_at,", query["select"])

    @mock.patch.object(export, "fetch_manhole_comments_by_display_name", return_value={})
    @mock.patch.object(export, "fetch_user_info", return_value={})
    @mock.patch.object(export, "get_effective_r2_public_base_url", return_value="https://images.example")
    def test_curated_photo_becomes_representative_and_first_gallery_item(
        self,
        _base_url,
        _users,
        _comments,
    ):
        photos = [
            _photo("new", shot_at="2026-03-01T00:00:00Z"),
            _photo("featured", shot_at="2026-01-01T00:00:00Z"),
        ]
        with mock.patch.object(export, "iter_photos", return_value=iter(photos)):
            payload = export.build_payload(
                include_private=False,
                batch_size=100,
                timeout=10,
                manhole_comment_display_name="tako",
                gallery_limit=5,
                featured_photo_overrides={"1": "featured"},
            )

        entry = payload["photos"]["1"]
        self.assertEqual(entry["photo_id"], "featured")
        self.assertEqual(entry["representative_source"], "curated")
        self.assertEqual(entry["gallery"][0]["photo_id"], "featured")

    @mock.patch.object(export, "fetch_manhole_comments_by_display_name", return_value={})
    @mock.patch.object(export, "fetch_user_info", return_value={})
    @mock.patch.object(export, "get_effective_r2_public_base_url", return_value="https://images.example")
    def test_public_photo_count_is_not_capped_by_the_gallery(self, *_mocks):
        photos = [_photo(f"p{i}", shot_at=f"2026-03-{i + 1:02d}T00:00:00Z") for i in range(4)]
        photos.append(_photo("private", shot_at="2026-04-01T00:00:00Z", is_public=False))
        with mock.patch.object(export, "iter_photos", return_value=iter(photos)):
            payload = export.build_payload(True, 100, 10, "tako", 2, {})
        entry = payload["photos"]["1"]
        self.assertEqual(len(entry["gallery"]), 2)
        self.assertEqual(entry["public_photo_count"], 4)

    def test_default_gallery_shows_the_representative_and_twelve_more(self):
        self.assertEqual(export.DEFAULT_GALLERY_LIMIT, 13)


class ToGalleryEntryTest(unittest.TestCase):
    def test_fields_and_display_name(self):
        photo = _photo("abc", shot_at="2026-01-02T03:04:05Z", user_id="uid-9")
        entry = export.to_gallery_entry(
            photo,
            "https://images.example.com",
            {"uid-9": {"display_name": "tako", "public_user_id": "pub-uid-9"}},
        )
        self.assertEqual(
            entry,
            {
                "photo_id": "abc",
                "url": "https://images.example.com/photos/abc.jpeg",
                "storage_key": "photos/abc.jpeg",
                "content_type": "image/jpeg",
                "created_at": "2026-01-01T00:00:00Z",
                "shot_at": "2026-01-02T03:04:05Z",
                "display_name": "tako",
                "public_user_id": "pub-uid-9",
                "crop": None,
            },
        )

    def test_unknown_user_gives_none_display_name_and_public_user_id(self):
        photo = _photo("abc", user_id="unknown")
        entry = export.to_gallery_entry(photo, "https://images.example.com", {})
        self.assertIsNone(entry["display_name"])
        self.assertIsNone(entry["public_user_id"])

    def test_missing_public_user_id_key_is_safe(self):
        # Older-shaped mapping entries that only carry display_name must not
        # crash lookups; public_user_id should degrade to None.
        photo = _photo("abc", user_id="uid-legacy")
        entry = export.to_gallery_entry(
            photo,
            "https://images.example.com",
            {"uid-legacy": {"display_name": "legacy"}},
        )
        self.assertEqual(entry["display_name"], "legacy")
        self.assertIsNone(entry["public_user_id"])


class ToPhotoEntryTest(unittest.TestCase):
    def test_includes_public_user_id(self):
        photo = _photo("abc", shot_at="2026-01-02T03:04:05Z", user_id="uid-9")
        entry = export.to_photo_entry(
            photo,
            "https://images.example.com",
            {"uid-9": {"display_name": "tako", "public_user_id": "pub-uid-9"}},
        )
        self.assertEqual(entry["display_name"], "tako")
        self.assertEqual(entry["public_user_id"], "pub-uid-9")

    def test_unknown_user_gives_none_public_user_id(self):
        photo = _photo("abc", user_id="unknown")
        entry = export.to_photo_entry(photo, "https://images.example.com", {})
        self.assertIsNone(entry["display_name"])
        self.assertIsNone(entry["public_user_id"])


if __name__ == "__main__":
    unittest.main()


PLUSH_TAGS = {
    "model": "scene_attrs/1",
    "rep_score": 3.2,
    "plush": True,
    "plush_score": 0.99,
    "plush_box": [0.5, 0.5, 0.9, 0.9],
    "lid": [0.1, 0.1, 0.5, 0.5],
    "crop": [0.0, 0.0, 0.75, 1.0],
    "scene": "wide_context",
}


def _tagged(photo_id, tags, created_at="2026-01-01T00:00:00Z", shot_at=None, is_public=True,
            is_landscape=False, user_id="user-1", comment=None) -> dict:
    photo = _photo(photo_id, shot_at=shot_at, created_at=created_at, is_public=is_public, user_id=user_id)
    photo["visit"] = {**photo["visit"], "id": f"visit-{photo_id}", "comment": comment}
    return {**photo, "is_landscape": is_landscape, "ai_tags": dict(tags)}


@mock.patch.object(export, "fetch_manhole_comments_by_display_name", return_value={})
@mock.patch.object(export, "get_effective_r2_public_base_url", return_value="https://images.example")
class TaggedPhotosTest(unittest.TestCase):
    """図鑑の写真ギャラリー（/gallery/plush/・/gallery/snow/）の特集データ。"""

    USERS = {
        "user-1": {"display_name": "  なまえ ", "public_user_id": "pub-1"},
        "user-2": {"display_name": None, "public_user_id": None},
    }

    def _build(self, photos, limit=300, include_private=False):
        with mock.patch.object(export, "iter_photos", return_value=iter(photos)), \
                mock.patch.object(export, "fetch_user_info", return_value=self.USERS) as users:
            payload, tagged = export.build_payloads(include_private, 100, 10, "tako", 13, {}, tagged_limit=limit)
        return payload, tagged, users

    def test_plush_needs_both_boxes_and_crop(self, *_mocks):
        no_box = {k: v for k, v in PLUSH_TAGS.items() if k != "plush_box"}
        _, tagged, _ = self._build([
            _tagged("clip", PLUSH_TAGS),
            _tagged("no-box", no_box),
            _tagged("not-plush", {**PLUSH_TAGS, "plush": False}),
        ])
        self.assertEqual([p["id"] for p in tagged["features"]["plush"]["photos"]], ["clip"])
        self.assertEqual(tagged["features"]["snow"]["photos"], [])

    def test_private_visits_never_enter_a_feature(self, *_mocks):
        _, tagged, _ = self._build([
            _tagged("private", {**PLUSH_TAGS, "snow": True}, is_public=False),
        ], include_private=True)
        self.assertEqual(tagged["features"]["plush"]["photos"], [])
        self.assertEqual(tagged["features"]["snow"]["photos"], [])

    def test_landscape_photos_enter_features_but_not_the_manhole_gallery(self, *_mocks):
        payload, tagged, users = self._build([
            _tagged("scenery", {"snow": True}, is_landscape=True, user_id="user-2"),
        ])
        self.assertEqual(payload["photos"], {})
        snow = tagged["features"]["snow"]["photos"]
        self.assertEqual([p["id"] for p in snow], ["scenery"])
        self.assertTrue(snow[0]["is_landscape"])
        # 風景だけの投稿者の名前も引く
        self.assertIn("user-2", users.call_args.args[0])

    def test_night_feet_landscape_features(self, *_mocks):
        _, tagged, _ = self._build([
            _tagged("night-old-shot", {"night": True}, created_at="2026-12-01T00:00:00Z", shot_at="2026-01-01T12:00:00Z"),
            _tagged("night-new-shot", {"night": True}, created_at="2026-11-01T00:00:00Z", shot_at="2026-10-01T12:00:00Z"),
            _tagged("feet", {"feet": True}),
            _tagged("scene-landscape", {"scene": "landscape"}, created_at="2026-11-02T00:00:00Z"),
            _tagged("poster-landscape", {}, is_landscape=True, created_at="2026-11-03T00:00:00Z"),
            _tagged("plain", {"scene": "centered_clean", "night": False, "feet": False}),
            _tagged("private-night", {"night": True}, is_public=False),
        ], include_private=True)
        features = tagged["features"]
        # 夜は撮影日の新しい順
        self.assertEqual([p["id"] for p in features["night"]["photos"]], ["night-new-shot", "night-old-shot"])
        self.assertEqual([p["id"] for p in features["feet"]["photos"]], ["feet"])
        # 風景は投稿者の「周辺の風景」と AI の scene=landscape の両方。投稿の新しい順
        self.assertEqual([p["id"] for p in features["landscape"]["photos"]], ["poster-landscape", "scene-landscape"])

    def test_tagged_photos_never_carry_visit_comments(self, *_mocks):
        # tagged-photos.json はコミットされる。ひとことは artifact（manhole-reviews.json の photo_comments）で渡す
        tags = {**PLUSH_TAGS, "snow": True, "night": True, "feet": True, "scene": "landscape",
                "plush_pokemon": ["フシギダネ"], "plush_pokemon_src": "human"}
        _, tagged, _ = self._build([_tagged("p1", tags, comment="ひとこと")])
        self.assertNotIn("ひとこと", json.dumps(tagged, ensure_ascii=False))
        for feature, entry in tagged["features"].items():
            self.assertNotIn("comment", entry["photos"][0], feature)

    def test_plush_is_newest_upload_first_and_snow_is_newest_shot_first(self, *_mocks):
        snow = {"snow": True}
        _, tagged, _ = self._build([
            _tagged("old-upload", PLUSH_TAGS, created_at="2026-01-01T00:00:00Z"),
            _tagged("new-upload", PLUSH_TAGS, created_at="2026-03-01T00:00:00Z"),
            _tagged("shot-last-winter", snow, created_at="2026-11-20T00:00:00Z", shot_at="2026-01-10T00:00:00Z"),
            _tagged("shot-this-month", snow, created_at="2026-11-01T00:00:00Z", shot_at="2026-11-01T00:00:00Z"),
            _tagged("no-shot-at", snow, created_at="2026-02-01T00:00:00Z"),
        ])
        self.assertEqual([p["id"] for p in tagged["features"]["plush"]["photos"]], ["new-upload", "old-upload"])
        self.assertEqual(
            [p["id"] for p in tagged["features"]["snow"]["photos"]],
            ["shot-this-month", "no-shot-at", "shot-last-winter"],
        )

    def test_limit_cuts_after_ordering_and_total_counts_everything(self, *_mocks):
        photos = [
            _tagged(f"s{i}", {"snow": True}, created_at=f"2026-11-{20 - i:02d}T00:00:00Z", shot_at=f"2025-01-{i + 1:02d}T00:00:00Z")
            for i in range(5)
        ]
        _, tagged, _ = self._build(photos, limit=2)
        snow = tagged["features"]["snow"]
        self.assertEqual(snow["total"], 5)
        # 撮影日の新しい2枚（投稿日が一番新しい s0 は撮影日が一番古い）
        self.assertEqual([p["id"] for p in snow["photos"]], ["s4", "s3"])
        self.assertEqual(tagged["limit"], 2)

    def test_entry_fields_follow_the_photo_site_and_leak_nothing(self, *_mocks):
        _, tagged, _ = self._build([
            _tagged("abc", PLUSH_TAGS, shot_at="2026-01-02T03:04:05Z", comment="  たのしい  "),
        ])
        self.assertTrue(tagged["success"])
        self.assertTrue(tagged["generated_at"].endswith("Z"))
        entry = tagged["features"]["plush"]["photos"][0]
        self.assertEqual(entry, {
            "id": "abc",
            "manhole_id": 1,
            "is_landscape": False,
            "plush_score": 0.99,
            "created_at": "2026-01-01T00:00:00Z",
            "shot_at": "2026-01-02T03:04:05Z",
            "poster_name": "なまえ",
            "poster_public_id": "pub-1",
            "ai_tags": {k: v for k, v in PLUSH_TAGS.items() if k not in ("model", "rep_score")},
        })
        text = json.dumps(tagged, ensure_ascii=False)
        for secret in ("user-1", "visit-abc", "visit_id", "storage_key", "photos/abc.jpeg", "images.example", "rep_score", "scene_attrs", "たのしい"):
            self.assertNotIn(secret, text)

    def test_by_manhole_keeps_old_photos_and_puts_each_photo_in_one_group(self, *_mocks):
        both = {**PLUSH_TAGS, "snow": True, "scene": "landscape"}
        named = {"plush": True, "plush_pokemon": ["フシギダネ"], "plush_pokemon_src": "human"}
        photos = [_tagged("hero", {"scene": "centered_clean", "lid_fits": True}), _tagged("both", both), _tagged("named-noclip", named), _tagged("private", both, is_public=False)]
        photos += [
            _tagged(f"l{i}", {"scene": "landscape"}, created_at=f"2026-02-{i + 1:02d}T00:00:00Z", comment="ひとこと")
            for i in range(export.MANHOLE_GROUP_LIMIT + 2)
        ]
        with mock.patch.object(export, "representative_photo_id", return_value="hero"):
            _, tagged, _ = self._build(photos, limit=1)  # 全国の上限は蓋ごとの分類に効かない
        groups = tagged["by_manhole"]["1"]
        self.assertEqual([p["id"] for p in groups["snow"]["photos"]], ["both"])
        self.assertEqual([p["id"] for p in groups["plush"]["photos"]], ["named-noclip"])
        self.assertEqual(groups["landscape"]["total"], export.MANHOLE_GROUP_LIMIT + 2)
        self.assertEqual([p["id"] for p in groups["landscape"]["photos"]], [f"l{i}" for i in range(export.MANHOLE_GROUP_LIMIT + 1, 1, -1)])
        self.assertEqual(set(groups["landscape"]["photos"][0]), {
            "id", "is_landscape", "created_at", "shot_at", "poster_name", "poster_public_id",
        })

    def test_by_manhole_landscape_puts_photos_that_show_the_place_first(self, *_mocks):
        low, big = [0.4, 0.7, 0.6, 0.9], [0.1, 0.5, 0.9, 1.0]
        tags = {
            "place-old": {"lid": low}, "place-new": {"lid": low}, "person": {"lid": low, "person": True},
            "big-lid": {"lid": big}, "upper-lid": {"lid": [0.4, 0.3, 0.6, 0.5]}, "no-lid": {}, "bad-lid": {"lid": "x"},
        }
        photos = [_tagged("hero", {})] + [
            _tagged(pid, {**t, "scene": "landscape"}, created_at=f"2026-02-{i + 1:02d}T00:00:00Z")
            for i, (pid, t) in enumerate(tags.items())
        ]
        with mock.patch.object(export, "representative_photo_id", return_value="hero"), \
                mock.patch.object(export, "MANHOLE_GROUP_LIMIT", 9):
            _, tagged, _ = self._build(photos)
        self.assertEqual(
            [p["id"] for p in tagged["by_manhole"]["1"]["landscape"]["photos"]],
            ["place-new", "place-old", "bad-lid", "no-lid", "upper-lid", "big-lid", "person"],
        )
        # /gallery/landscape/ の並びは投稿の新しい順のまま
        self.assertEqual(tagged["features"]["landscape"]["photos"][0]["id"], "bad-lid")

    def test_by_manhole_total_never_counts_the_representative(self, *_mocks):
        # 代表が新しくても、上限の外の古い写真でも、総数は代表を除いた枚数
        photos = [
            _tagged(f"l{i}", {"scene": "landscape"}, created_at=f"2026-02-{i + 1:02d}T00:00:00Z") for i in range(7)
        ]
        for hero in ("l0", "l6"):
            with mock.patch.object(export, "representative_photo_id", return_value=hero):
                payload, tagged, _ = self._build(photos)
            self.assertEqual(payload["photos"]["1"]["photo_id"], hero)
            group = tagged["by_manhole"]["1"]["landscape"]
            self.assertEqual(group["total"], 6)
            self.assertEqual(len(group["photos"]), export.MANHOLE_GROUP_LIMIT)
            self.assertNotIn(hero, [p["id"] for p in group["photos"]])

    def test_unknown_poster_becomes_null(self, *_mocks):
        _, tagged, _ = self._build([
            _tagged("abc", {"snow": True}, user_id="nobody", comment="   "),
        ])
        entry = tagged["features"]["snow"]["photos"][0]
        self.assertIsNone(entry["poster_name"])
        self.assertIsNone(entry["poster_public_id"])
        self.assertEqual(entry["plush_score"], 0.0)

    def test_valid_plush_pokemon_shapes(self, *_mocks):
        ok = export.valid_plush_pokemon
        self.assertEqual(ok({"plush_pokemon": ["フシギダネ"], "plush_pokemon_src": "human"}), (["フシギダネ"], "human"))
        self.assertEqual(ok({"plush_pokemon": ["a", "b", "c"], "plush_pokemon_src": "model"}), (["a", "b", "c"], "model"))
        for bad in (
            {"plush_pokemon": ["フシギダネ"]},  # 対でない
            {"plush_pokemon_src": "human"},
            {"plush_pokemon": ["a"], "plush_pokemon_src": "robot"},
            {"plush_pokemon": [], "plush_pokemon_src": "human"},
            {"plush_pokemon": ["a", "b", "c", "d"], "plush_pokemon_src": "human"},
            {"plush_pokemon": ["x" * 21], "plush_pokemon_src": "human"},
            {"plush_pokemon": [""], "plush_pokemon_src": "human"},
            {"plush_pokemon": [" "], "plush_pokemon_src": "human"},
            {"plush_pokemon": [1], "plush_pokemon_src": "human"},
            {"plush_pokemon": "フシギダネ", "plush_pokemon_src": "human"},
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(ok(bad))
        self.assertIsNone(ok(None))

    def test_invalid_plush_pokemon_is_dropped_from_entries_as_a_pair(self, *_mocks):
        _, tagged, _ = self._build([
            _tagged("good", {**PLUSH_TAGS, "plush_pokemon": ["フシギダネ"], "plush_pokemon_src": "model"}),
            _tagged("bad-src", {**PLUSH_TAGS, "plush_pokemon": ["フシギダネ"], "plush_pokemon_src": "x"}),
            _tagged("unpaired", {**PLUSH_TAGS, "plush_pokemon": ["フシギダネ"]}),
        ])
        by_id = {p["id"]: p["ai_tags"] for p in tagged["features"]["plush"]["photos"]}
        self.assertEqual(by_id["good"]["plush_pokemon"], ["フシギダネ"])
        self.assertEqual(by_id["good"]["plush_pokemon_src"], "model")
        for photo_id in ("bad-src", "unpaired"):
            self.assertNotIn("plush_pokemon", by_id[photo_id])
            self.assertNotIn("plush_pokemon_src", by_id[photo_id])
        self.assertEqual([p["id"] for p in tagged["plush_pokemon"]["photos"]], ["good"])

    def test_named_photos_are_kept_beyond_the_plush_limit(self, *_mocks):
        named = {"plush_pokemon": ["ピカチュウ"], "plush_pokemon_src": "human"}
        photos = [_tagged(f"n{i}", {**PLUSH_TAGS, **named}, created_at=f"2026-01-{i + 1:02d}T00:00:00Z", comment="ひとこと") for i in range(3)]
        photos += [_tagged(f"u{i}", PLUSH_TAGS, created_at=f"2026-02-{i + 1:02d}T00:00:00Z") for i in range(3)]
        # 切り抜けない（plush_box 無し）が名前は付いている写真、非公開、風景
        no_clip = {k: v for k, v in PLUSH_TAGS.items() if k != "plush_box"}
        photos.append(_tagged("noclip", {**no_clip, **named}, created_at="2026-03-01T00:00:00Z"))
        photos.append(_tagged("private", {**PLUSH_TAGS, **named}, is_public=False))
        photos.append(_tagged("land", {**PLUSH_TAGS, **named}, is_landscape=True, created_at="2026-03-02T00:00:00Z"))
        _, tagged, _ = self._build(photos, limit=2)
        plush = tagged["features"]["plush"]
        # 既存の features.plush は今まで通り上限で切れる（/gallery/plush/ の枚数・注記が変わらない）
        self.assertEqual(plush["total"], 7)
        self.assertEqual(len(plush["photos"]), 2)
        # 名前付きは上限の外でも全部。投稿の新しい順
        self.assertEqual([p["id"] for p in tagged["plush_pokemon"]["photos"]], ["land", "noclip", "n2", "n1", "n0"])
        self.assertEqual(tagged["plush_pokemon"]["total"], 5)
        # ひとこと・投稿者は名前付きの項目に載せない（リポジトリにコミットしない）
        for entry in tagged["plush_pokemon"]["photos"]:
            for key in ("comment", "poster_name", "poster_public_id"):
                self.assertNotIn(key, entry)

    def test_plush_pokemon_key_is_present_and_empty_without_names(self, *_mocks):
        _, tagged, _ = self._build([_tagged("abc", PLUSH_TAGS)])
        self.assertEqual(tagged["plush_pokemon"], {"total": 0, "photos": []})

    def test_latest_payload_is_unchanged_by_tagged_photos(self, *_mocks):
        photos = [_tagged("abc", PLUSH_TAGS)]
        with mock.patch.object(export, "iter_photos", return_value=iter([dict(p) for p in photos])), \
                mock.patch.object(export, "fetch_user_info", return_value=self.USERS):
            only_latest = export.build_payload(False, 100, 10, "tako", 13, {})
        payload, _, _ = self._build(photos)
        only_latest.pop("generated_at")
        payload.pop("generated_at")
        self.assertEqual(payload, only_latest)
