import importlib.util
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).with_name("import_design_manholes.py")
ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("import_design_manholes", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"Could not load {MODULE_PATH}")
importer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(importer)


class ImportDesignManholesTests(unittest.TestCase):
    def setUp(self):
        self.submission = importer.normalize_submission(
            {
                "id": "submission-1",
                "title": "  テスト蓋  ",
                "description": "説明",
                "submitter_name": "投稿者",
                "latitude": 35.0,
                "longitude": 135.0,
                "width": 100,
                "height": 200,
                "created_at": "2026-07-10T00:00:00Z",
                "photo_url": "/api/design-manholes/submission-1/photo?size=small",
            }
        )

    def _api(self, total, ignore_offset=False):
        """total 枚ある API のふり。呼ばれた (limit, offset) を self.calls に残す。"""
        rows = [
            {"id": f"s-{i:04d}", "title": "蓋", "description": None, "latitude": 35.0, "longitude": 135.0,
             "created_at": f"2026-07-10T00:{i // 60:02d}:{i % 60:02d}Z",
             "photo_url": f"/api/design-manholes/s-{i:04d}/photo?size=small"}
            for i in range(total)
        ]
        rows.reverse()  # API は新しい順
        self.calls = []

        def fetch_json(url, params=None):
            limit, offset = int(params["limit"]), 0 if ignore_offset else int(params["offset"])
            self.calls.append((int(params["limit"]), int(params["offset"])))
            return {"success": True, "design_manholes": rows[offset:offset + min(limit, 200)]}

        return fetch_json

    def _fetch(self, total, limit=1000, **kwargs):
        original = importer.fetch_json
        importer.fetch_json = self._api(total, **kwargs)
        try:
            return importer.fetch_submissions(limit)
        finally:
            importer.fetch_json = original

    def test_fetch_submissions_reads_every_page(self):
        submissions = self._fetch(450)

        self.assertEqual(len(submissions), 450)
        self.assertEqual(len({item["id"] for item in submissions}), 450)
        self.assertEqual(self.calls, [(200, 0), (200, 200), (200, 400)])
        # 古い順に並べ直す（今までと同じ）
        self.assertEqual(submissions[0]["id"], "s-0000")

    def test_fetch_submissions_stops_after_a_short_page(self):
        self.assertEqual(len(self._fetch(150)), 150)
        self.assertEqual(self.calls, [(200, 0)])
        # ちょうど1ページ分のときは、次のページが空なのを見てから終わる
        self.assertEqual(len(self._fetch(200)), 200)
        self.assertEqual(self.calls, [(200, 0), (200, 200)])

    def test_fetch_submissions_fails_when_api_ignores_offset(self):
        # offset を知らない古い API は同じ200枚を返し続ける。黙って200枚で終わらせない
        with self.assertRaisesRegex(ValueError, "duplicate IDs"):
            self._fetch(450, ignore_offset=True)

    def test_fetch_submissions_stops_at_the_limit_for_the_truncation_guard(self):
        submissions = self._fetch(450, limit=400)

        self.assertEqual(len(submissions), 400)
        with self.assertRaisesRegex(ValueError, "limit"):
            importer.validate_snapshot_size(submissions, [], 400, False, False)

    def test_normalize_submission_drops_submitter_name(self):
        self.assertNotIn("submitter_name", self.submission)

    def test_normalize_submission_makes_photo_url_absolute(self):
        self.assertEqual(self.submission["title"], "テスト蓋")
        self.assertEqual(
            self.submission["photo_url"],
            "https://pokefuta.com/api/design-manholes/submission-1/photo?size=small",
        )

    def test_geocode_cache_only_resolves_new_coordinates(self):
        calls = []

        def resolver(latitude, longitude):
            calls.append((latitude, longitude))
            return {"prefecture": "大阪府", "city": "大阪市", "address": "大阪府大阪市"}

        cache = importer.geocode_submissions(
            [self.submission], {}, resolver, sleep_seconds=0
        )
        cache = importer.geocode_submissions(
            [self.submission], cache, resolver, sleep_seconds=0
        )

        self.assertEqual(calls, [(35.0, 135.0)])
        self.assertEqual(len(cache), 1)

    def test_incomplete_geocode_cache_is_retried(self):
        calls = []

        def resolver(latitude, longitude):
            calls.append((latitude, longitude))
            return {"prefecture": "北海道", "city": "当別町", "address": "北海道当別町"}

        cache = importer.geocode_submissions(
            [self.submission],
            {"35.0000000,135.0000000": {"prefecture": "", "city": "", "address": "町名"}},
            resolver,
            sleep_seconds=0,
        )

        self.assertEqual(calls, [(35.0, 135.0)])
        self.assertEqual(cache["35.0000000,135.0000000"]["prefecture"], "北海道")

    def test_single_gundam_candidate_auto_matches(self):
        references = {
            "gundam": [
                {"id": "5", "title": "既存蓋", "lat": 35.0001, "lng": 135.0001}
            ]
        }
        records = importer.build_public_records(
            [self.submission],
            {
                "35.0000000,135.0000000": {
                    "prefecture": "大阪府",
                    "city": "大阪市",
                    "address": "大阪府大阪市",
                }
            },
            {},
            references,
            "2026-07-14T00:00:00Z",
        )

        self.assertEqual(records[0]["canonical_ref"], "gundam:5")
        self.assertEqual(records[0]["review_status"], "auto_matched")
        self.assertEqual(records[0]["status"], "active")
        self.assertEqual(records[0]["nearby_refs"][0]["ref"], "gundam:5")
        self.assertNotIn("submitter_name", records[0])
        self.assertEqual(importer.select_public_records(records), records)
        self.assertEqual(importer.select_review_records(records), [])

    def test_two_candidates_wait_for_review(self):
        references = {
            "gundam": [{"id": "5", "title": "既存蓋", "lat": 35.0001, "lng": 135.0001}],
            "character": [{"id": "zls-1", "title": "別の蓋", "lat": 35.0002, "lng": 135.0}],
        }
        records = importer.build_public_records(
            [self.submission], {}, {}, references, "2026-07-14T00:00:00Z"
        )

        self.assertIsNone(records[0]["canonical_ref"])
        self.assertEqual(records[0]["review_status"], "needs_review")
        self.assertEqual(importer.select_public_records(records), [])

    def test_reviewed_distinct_override_blocks_auto_match(self):
        references = {
            "gundam": [{"id": "5", "title": "既存蓋", "lat": 35.0001, "lng": 135.0001}]
        }
        records = importer.build_public_records(
            [self.submission],
            {},
            {"submission-1": {"review_status": "reviewed_distinct"}},
            references,
            "2026-07-14T00:00:00Z",
        )

        self.assertIsNone(records[0]["canonical_ref"])
        self.assertEqual(records[0]["review_status"], "reviewed_distinct")
        self.assertEqual(importer.select_public_records(records), records)

    def test_official_pokefuta_candidate_does_not_hold_publication(self):
        """写真館が「別のマンホール」と確かめて公開した投稿を、ポケふたの近さだけで止めない。"""
        submission = {
            **self.submission,
            "latitude": 40.5379444444444,
            "longitude": 141.558027777778,
        }
        references = {
            "pokefuta": [
                {
                    "id": "157",
                    "title": "青森県/八戸市",
                    "lat": 40.537937,
                    "lng": 141.558034,
                }
            ]
        }

        records = importer.build_public_records(
            [submission], {}, {}, references, "2026-08-08T00:00:00Z"
        )

        self.assertEqual(records[0]["nearby_refs"][0]["ref"], "pokefuta:157")
        self.assertLessEqual(records[0]["nearby_refs"][0]["distance_m"], 1)
        self.assertIsNone(records[0]["canonical_ref"])
        self.assertEqual(records[0]["review_status"], "pending")
        self.assertEqual(records[0]["status"], "active")
        self.assertEqual(importer.select_public_records(records), records)
        self.assertEqual(importer.select_review_records(records), [])

    def test_pokefuta_candidate_does_not_block_character_auto_match(self):
        references = {
            "pokefuta": [{"id": "157", "title": "公式", "lat": 35.0001, "lng": 135.0}],
            "character": [{"id": "zls-1", "title": "既存蓋", "lat": 35.0, "lng": 135.0001}],
        }
        records = importer.build_public_records(
            [self.submission], {}, {}, references, "2026-08-08T00:00:00Z"
        )

        self.assertEqual(records[0]["canonical_ref"], "character:zls-1")
        self.assertEqual(records[0]["review_status"], "auto_matched")

    def test_source_url_links_to_individual_submission_page(self):
        records = importer.build_public_records(
            [self.submission],
            {},
            {},
            {},
            "2026-07-14T00:00:00Z",
        )

        self.assertEqual(
            records[0]["source_url"],
            "https://pokefuta.com/design-manholes/submission-1",
        )

    def test_manual_tags_are_carried_and_absent_when_empty(self):
        tagged, plain = (
            importer.build_public_records(
                [self.submission], {}, {"submission-1": override}, {}, "2026-07-14T00:00:00Z"
            )[0]
            for override in ({"tags": ["carp"]}, {"tags": []})
        )

        self.assertEqual(tagged["tags"], ["carp"])
        self.assertNotIn("tags", plain)

    def test_manual_override_links_canonical_record(self):
        records = importer.build_public_records(
            [self.submission],
            {},
            {"submission-1": {"canonical_ref": "gundam:5"}},
            {},
            "2026-07-14T00:00:00Z",
        )

        self.assertEqual(records[0]["canonical_ref"], "gundam:5")
        self.assertEqual(records[0]["review_status"], "matched")
        self.assertEqual(records[0]["status"], "active")
        self.assertEqual(importer.select_public_records(records), records)

    def test_manual_review_status_can_clear_nearby_candidate(self):
        references = {
            "pokefuta": [
                {"id": "10", "title": "近くの別の蓋", "lat": 35.0001, "lng": 135.0001}
            ]
        }
        records = importer.build_public_records(
            [self.submission],
            {},
            {"submission-1": {"review_status": "reviewed_distinct"}},
            references,
            "2026-07-14T00:00:00Z",
        )

        self.assertEqual(records[0]["review_status"], "reviewed_distinct")
        self.assertEqual(records[0]["status"], "active")
        self.assertEqual(records[0]["nearby_refs"][0]["ref"], "pokefuta:10")
        self.assertEqual(importer.select_public_records(records), records)

    def test_public_selection_is_fail_closed(self):
        base_record = {
            "source_id": "submission-1",
            "status": "active",
            "review_status": "pending",
        }
        publishable = [
            {**base_record, "source_id": "pending", "review_status": "pending"},
            {**base_record, "source_id": "matched", "review_status": "matched"},
            {
                **base_record,
                "source_id": "reviewed-distinct",
                "review_status": "reviewed_distinct",
            },
        ]
        quarantined = [
            {**base_record, "source_id": "hidden", "status": "hidden"},
            {**base_record, "source_id": "status-pending", "status": "pending"},
            {
                **base_record,
                "source_id": "unknown-review",
                "review_status": "future_state",
            },
            {
                **base_record,
                "source_id": "needs-review",
                "review_status": "needs_review",
            },
        ]

        records = publishable + quarantined

        self.assertEqual(importer.select_public_records(records), publishable)
        self.assertEqual(importer.select_review_records(records), quarantined)

    def test_unchanged_record_preserves_last_updated(self):
        initial = importer.build_public_records(
            [self.submission], {}, {}, {}, "2026-07-14T00:00:00Z"
        )
        repeated = importer.build_public_records(
            [self.submission],
            {},
            {},
            {},
            "2026-07-15T00:00:00Z",
            previous_records=initial,
        )

        self.assertEqual(repeated[0]["last_updated"], "2026-07-14T00:00:00Z")

    def test_snapshot_at_capacity_requires_pagination(self):
        with self.assertRaisesRegex(ValueError, "pagination is required"):
            importer.validate_snapshot_size(
                [self.submission], [], limit=1, allow_shrink=False, allow_truncated=False
            )

    def test_public_map_loads_community_dataset_and_filter(self):
        source = (ROOT / "apps/web/gmanhole_map.html").read_text(encoding="utf-8")

        self.assertIn("fetchOptionalNdjson('./design_manholes.ndjson')", source)
        self.assertIn("id=\"chk-community\"", source)
        self.assertIn("buildCommunityPopup(d)", source)
        self.assertIn("communityByCanonicalRef", source)
        # 既存の図鑑へ紐付いた投稿（canonical_ref あり）はピンを作らない。
        # 件数・都道府県の一覧は地図上のピン（allMarkers）から数えるので、これで二重に数えない
        self.assertIn(
            "communityData.filter(d => d.status === 'active' && !d.canonical_ref).forEach",
            source,
        )

    def test_public_map_shows_linked_photo_in_character_popup(self):
        """設置場所にひも付いた投稿の写真は、ピンだけでなく吹き出しにも出す。"""
        source = (ROOT / "apps/web/gmanhole_map.html").read_text(encoding="utf-8")
        popup = source.split("function buildCharacterPopup(d){", 1)[1].split("function buildCommunityPopup(d){", 1)[0]

        self.assertIn("latestLinkedPhoto(d, 'character')", popup)
        self.assertIn("photoUrl: photo ?", popup)

    def test_pages_deploy_copies_public_dataset(self):
        workflow = (ROOT / ".github/workflows/pages-deploy.yml").read_text(encoding="utf-8")

        self.assertIn("cp docs/design_manholes.ndjson dist/design_manholes.ndjson", workflow)

    def test_update_workflow_runs_create_pr_even_when_diff_disappears(self):
        workflow = (ROOT / ".github/workflows/update-design-manholes.yml").read_text(
            encoding="utf-8"
        )

        self.assertNotIn("if: steps.diff.outputs.changed == 'true'", workflow)
        self.assertIn("# Family B:", workflow)
        self.assertIn("concurrency:", workflow)
        self.assertIn("timeout-minutes:", workflow)
        self.assertIn("dataset/design_manhole_review_queue.ndjson", workflow)


if __name__ == "__main__":
    unittest.main()
