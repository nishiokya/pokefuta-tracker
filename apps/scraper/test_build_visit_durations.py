from __future__ import annotations

import unittest
from pathlib import Path

from apps.tools import build_visit_durations as MODULE


def _manhole(mid: str) -> dict:
    return {"id": mid, "prefecture": "大阪府", "municipality": "東大阪", "is_active": "t"}


def _visit(vid: str, user: str, mid: str, shot: str, is_public: str = "t") -> dict:
    # created_at は撮影の1日後（投稿時刻と同じ shot_at は除外されるので、離しておく）
    return {"id": vid, "user_id": user, "manhole_id": mid, "shot_at": f"2026-10-01 {shot}+00",
            "created_at": "2026-10-02 00:00:00+00", "is_public": is_public}


def _trip(user: str, minutes: int, is_public: str = "t", first: str = "1") -> list[dict]:
    second = "2" if first == "1" else "1"
    return [
        _visit(f"{user}a", user, first, "01:00:00", is_public),
        _visit(f"{user}b", user, second, f"{1 + minutes // 60:02d}:{minutes % 60:02d}:00", is_public),
    ]


class BuildTest(unittest.TestCase):
    manholes = [_manhole("1"), _manhole("2")]

    def build(self, visits: list[dict], photos: set[str] | None = None) -> list[dict]:
        return MODULE.build(self.manholes, visits, [], photos or {v["id"] for v in visits})

    def test_needs_three_public_people(self) -> None:
        two_public = _trip("u0", 60) + _trip("u1", 60) + _trip("p0", 60, "f") + _trip("p1", 60, "f")
        self.assertEqual(self.build(two_public), [])
        self.assertEqual(len(self.build(two_public + _trip("u2", 60))), 1)

    def test_durations_include_private_records(self) -> None:
        """出すかどうかは公開の人数で決め、時間の幅は非公開も含めて計算する。"""
        visits = _trip("u0", 30) + _trip("u1", 30) + _trip("u2", 30)
        visits += _trip("p0", 120, "f") + _trip("p1", 120, "f") + _trip("p2", 120, "f")
        entry = self.build(visits)[0]
        self.assertEqual((entry["p25_minutes"], entry["p75_minutes"]), (30, 120))

    def test_no_head_count_in_the_output(self) -> None:
        entry = self.build(_trip("u0", 60) + _trip("u1", 60) + _trip("u2", 60))[0]
        self.assertNotIn("people", entry)
        self.assertNotIn("common_order_people", entry)

    def test_common_order_comes_from_public_records_only(self) -> None:
        public = _trip("u0", 60) + _trip("u1", 60) + _trip("u2", 60, first="2")
        private = sum((_trip(f"p{n}", 60, "f", first="2") for n in range(5)), [])
        # 公開の3人は同じ道筋（往復は同じ）なので出る。非公開は道筋の数に入らない
        self.assertEqual(self.build(public + private)[0]["common_order"], ["1", "2"])

    def test_photoless_visits_are_not_counted(self) -> None:
        visits = _trip("u0", 60) + _trip("u1", 60) + _trip("u2", 60)
        photos = {v["id"] for v in visits} - {"u0a"}
        self.assertEqual(self.build(visits, photos), [])

    def test_measured_on_comes_from_the_backup_not_today(self) -> None:
        path = Path("/home/x/backups/pokefuta/db/2026-09-30T0416+0900/data.sql")
        self.assertEqual(MODULE.measured_on_from_path(path), "2026-09-30")
        self.assertIsNone(MODULE.measured_on_from_path(Path("/tmp/data.sql")))


def _day(user: str, stops: list[tuple[str, str]], is_public: str = "t") -> list[dict]:
    """1人の1日: [(蓋, 撮影時刻)] の順に撮る。"""
    return [_visit(f"{user}{i}", user, mid, shot, is_public) for i, (mid, shot) in enumerate(stops)]


# 153 の位置（父島）。EWKB（SRID 4326）の16進
POINT_153 = "0101000020E610000008ABB18435C66140B7990AF148183B40"


class BuildNextTest(unittest.TestCase):
    manholes = [_manhole("1"), _manhole("2"), _manhole("3")]

    def build(self, visits: list[dict], manholes: list[dict] | None = None) -> dict:
        return MODULE.build_next(manholes or self.manholes, visits, {v["id"] for v in visits})

    def three(self, stops: list[tuple[str, str]], prefix: str = "u", is_public: str = "t") -> list[dict]:
        return sum((_day(f"{prefix}{n}", stops, is_public) for n in range(3)), [])

    def test_needs_three_public_people(self) -> None:
        stops = [("1", "01:00:00"), ("2", "01:30:00")]
        two = _day("u0", stops) + _day("u1", stops) + _day("p0", stops, "f") + _day("p1", stops, "f")
        self.assertEqual(self.build(two), {})
        self.assertEqual(self.build(two + _day("u2", stops)), {"1": [{"id": "2", "median_minutes": 30}]})

    def test_direction_is_kept(self) -> None:
        """A の次に B は、B の次に A とは別に数える。"""
        result = self.build(self.three([("1", "01:00:00"), ("2", "01:30:00")]))
        self.assertIn("1", result)
        self.assertNotIn("2", result)

    def test_minutes_include_private_records(self) -> None:
        visits = self.three([("1", "01:00:00"), ("2", "01:10:00")])
        visits += self.three([("1", "01:00:00"), ("2", "03:00:00")], prefix="p", is_public="f")
        self.assertEqual(self.build(visits)["1"][0]["median_minutes"], 65)

    def test_reshoot_of_the_same_lid_is_skipped(self) -> None:
        stops = [("1", "01:00:00"), ("1", "01:05:00"), ("2", "01:30:00")]
        self.assertEqual(self.build(self.three(stops)), {"1": [{"id": "2", "median_minutes": 30}]})

    def test_private_lid_in_between_breaks_the_pair(self) -> None:
        """間に非公開で撮った蓋がある A→B は、本当の「次」ではないので数えない。"""
        visits = []
        for n in range(3):
            visits += _day(f"u{n}", [("1", "01:00:00")])
            visits.append(_visit(f"u{n}p", f"u{n}", "3", "01:10:00", "f"))
            visits.append(_visit(f"u{n}b", f"u{n}", "2", "01:30:00"))
        self.assertNotIn("2", [s["id"] for s in self.build(visits).get("1", [])])

    def test_public_records_must_be_in_the_same_order(self) -> None:
        """非公開で A→公開で B→公開で A を撮り直した日は、公開の記録は B→A なので A→B には数えない。"""
        visits = []
        for n in range(3):
            visits.append(_visit(f"u{n}a", f"u{n}", "1", "01:00:00", "f"))
            visits.append(_visit(f"u{n}b", f"u{n}", "2", "01:30:00"))
            visits.append(_visit(f"u{n}c", f"u{n}", "1", "02:00:00"))
        self.assertNotIn("1", self.build(visits))

    def test_other_days_are_not_joined(self) -> None:
        visits = []
        for n in range(3):
            visits.append(_visit(f"u{n}a", f"u{n}", "1", "01:00:00"))
            later = _visit(f"u{n}b", f"u{n}", "2", "01:00:00")
            later["shot_at"] = "2026-10-03 01:00:00+00"
            later["created_at"] = "2026-10-04 00:00:00+00"
            visits.append(later)
        self.assertEqual(self.build(visits), {})

    def test_more_people_first_then_nearer(self) -> None:
        visits = self.three([("1", "01:00:00"), ("3", "01:30:00")], prefix="a")
        visits += self.three([("1", "01:00:00"), ("2", "01:30:00")], prefix="b")
        visits += _day("c0", [("1", "01:00:00"), ("2", "01:30:00")])
        self.assertEqual([s["id"] for s in self.build(visits)["1"]], ["2", "3"])

    def test_ties_go_to_the_nearer_lid(self) -> None:
        manholes = [dict(_manhole("1"), location=POINT_153), dict(_manhole("2"), location="\\N"),
                    dict(_manhole("3"), location=POINT_153)]
        visits = self.three([("1", "01:00:00"), ("2", "01:30:00")], prefix="a")
        visits += self.three([("1", "01:00:00"), ("3", "01:30:00")], prefix="b")
        # 2 は位置が読めない（距離は無限大）ので、同じ人数なら位置のある 3 が先
        self.assertEqual([s["id"] for s in self.build(visits, manholes)["1"]], ["3", "2"])

    def test_no_head_count_in_the_output(self) -> None:
        stop = self.build(self.three([("1", "01:00:00"), ("2", "01:30:00")]))["1"][0]
        self.assertEqual(set(stop), {"id", "median_minutes"})

    def test_manhole_points_reads_ewkb(self) -> None:
        points = MODULE.manhole_points([{"id": "153", "location": POINT_153}, {"id": "x", "location": "\\N"}])
        self.assertEqual(set(points), {"153"})
        lat, lng = points["153"]
        self.assertAlmostEqual(lat, 27.094863, places=5)
        self.assertAlmostEqual(lng, 142.194033, places=5)


if __name__ == "__main__":
    unittest.main()
