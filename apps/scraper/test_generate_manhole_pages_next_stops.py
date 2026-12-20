"""蓋の詳細「次に寄れるポケふた」: 次に行った記録（visit_durations.json の next）があればその順、無ければ直線距離の順。

docs/next-manhole-from-records.md
"""

import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("generate_manhole_pages.py")
SPEC = importlib.util.spec_from_file_location("generate_manhole_pages", MODULE_PATH)
pages = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(pages)


def _m(mid: str, lat: float, lng: float, city: str = "東大阪") -> dict:
    return {
        "id": mid, "prefecture": "大阪府", "city": city, "address": "", "lat": lat, "lng": lng,
        "pokemons": ["ピカチュウ"], "titles": [], "tags": [],
    }


MANHOLES = [
    _m("1", 34.68, 135.60),
    _m("2", 34.681, 135.601),   # 1 から 0.1km ほど（距離順なら先頭）
    _m("3", 34.70, 135.62),     # 1 から 3km ほど
    _m("4", 35.00, 135.76),     # 1 から 40km ほど（30km の上限の外）
]
NEXT = {"measured_on": "2026-12-20", "next": {"1": [{"id": "4", "median_minutes": 52}, {"id": "3", "median_minutes": 18}]}}


def _html(rel: dict, trip: dict | None = None) -> str:
    return pages.generate_html(
        MANHOLES[0], None, {}, rel["nearby"], [], 4, [], {},
        nearby_count=rel["nearby_count"],
        trip=trip,
        next_stops=rel["next"],
        next_measured_on=rel["next_measured_on"],
    )


def _nearby_section(html: str) -> str:
    start = html.index("<section id='nearby'")
    return html[start:html.index("</section>", start)]


class RelatedNextTest(unittest.TestCase):
    def test_next_keeps_record_order_and_has_no_30km_cap(self) -> None:
        rel = pages.RelatedIndex(MANHOLES, NEXT).related(MANHOLES[0])
        self.assertEqual([m["id"] for m, _, _ in rel["next"]], ["4", "3"])
        self.assertEqual([minutes for _, _, minutes in rel["next"]], [52, 18])
        self.assertGreater(rel["next"][0][1], 30)
        # 距離順のほう（ヒーローの「30km以内にN件」）は変わらない
        self.assertEqual([m["id"] for m, _ in rel["nearby"]], ["2", "3"])

    def test_unknown_lids_are_skipped(self) -> None:
        data = {"measured_on": "2026-12-20", "next": {"1": [{"id": "999"}, {"id": "3", "median_minutes": 18}]}}
        rel = pages.RelatedIndex(MANHOLES, data).related(MANHOLES[0])
        self.assertEqual([m["id"] for m, _, _ in rel["next"]], ["3"])

    def test_without_data_next_is_empty(self) -> None:
        rel = pages.RelatedIndex(MANHOLES).related(MANHOLES[0])
        self.assertEqual(rel["next"], [])


class NearbySectionTest(unittest.TestCase):
    def test_record_order_with_lead_and_travel_time(self) -> None:
        section = _nearby_section(_html(pages.RelatedIndex(MANHOLES, NEXT).related(MANHOLES[0])))
        self.assertIn("同じ日に次に撮りに行ったポケふたです。多い順に並べています（2026年12月20日時点）。", section)
        self.assertLess(section.index("/manholes/4/"), section.index("/manholes/3/"))
        self.assertNotIn("/manholes/2/", section)  # 記録の無い近い蓋で埋めない
        self.assertIn("次の撮影まで 約50分", section)
        self.assertIn("次の撮影まで 約20分", section)
        self.assertIn(pages.NEXT_STOPS_TIME_NOTE, section)
        self.assertIn("&quot;basis&quot;: &quot;next_record&quot;", section)
        self.assertIn("&quot;position&quot;: 1", section)

    def test_falls_back_to_distance_with_its_own_lead(self) -> None:
        section = _nearby_section(_html(pages.RelatedIndex(MANHOLES).related(MANHOLES[0])))
        self.assertIn(pages.NEARBY_DISTANCE_LEAD, section)
        self.assertNotIn("次に撮りに行った", section)
        self.assertLess(section.index("/manholes/2/"), section.index("/manholes/3/"))
        self.assertNotIn("次の撮影まで", section)
        self.assertIn("&quot;basis&quot;: &quot;distance&quot;", section)

    def test_view_event_carries_the_basis(self) -> None:
        with_records = _html(pages.RelatedIndex(MANHOLES, NEXT).related(MANHOLES[0]))
        without = _html(pages.RelatedIndex(MANHOLES).related(MANHOLES[0]))
        self.assertIn('nearby_basis: "next_record"', with_records)
        self.assertIn('nearby_basis: "distance"', without)

    def test_30km_badge_links_to_the_section_only_when_it_lists_by_distance(self) -> None:
        with_records = _html(pages.RelatedIndex(MANHOLES, NEXT).related(MANHOLES[0]))
        without = _html(pages.RelatedIndex(MANHOLES).related(MANHOLES[0]))
        self.assertIn("<span class='hero-badge'>30km以内に2件</span>", with_records)
        self.assertNotIn("href='#nearby'>30km以内", with_records)
        self.assertIn("href='#nearby'>30km以内に2件</a>", without)

    def test_trip_area_lids_keep_the_trip_section(self) -> None:
        rel = pages.RelatedIndex(MANHOLES, NEXT).related(MANHOLES[0])
        trip = {
            "name": "東大阪", "count": 2, "text": "", "common": True, "path": "/trip/higashiosaka/",
            "route": [MANHOLES[0], MANHOLES[2]], "legs": [3.0],
        }
        html = _html(rel, trip)
        self.assertIn("東大阪のポケふた2枚を回る", html)
        self.assertNotIn("次に撮りに行った", html)


if __name__ == "__main__":
    unittest.main()
