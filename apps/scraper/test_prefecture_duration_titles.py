"""県ページの title・説明文に「1日で回る所要時間」を出す試し（愛知・千葉・栃木）を見る。"""
from __future__ import annotations

import html
import importlib.util
import re
import unittest
from pathlib import Path

HERE = Path(__file__).parent


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


PREF = _load("generate_prefecture_pages")
records = [r for r in PREF.load_records(PREF.DEFAULT_MANHOLES) if r.get("status", "active") == "active"]
rankings = PREF.build_rankings(records)
pokemon = PREF.load_pokemon_slugs(PREF.DEFAULT_POKEMON)
trivia = PREF.load_trivia(PREF.DEFAULT_TRIVIA)


def _installed(prefecture: str) -> list[dict]:
    return [r for r in records if r.get("prefecture") == prefecture and r.get("installed") is not False]


# 本番の集計（visit_durations.json）の中身に依存しないよう、県の蓋の組から作る。
# 日次デプロイで走るので、集計の更新でテストが落ちないようにする
def _whole(prefecture: str) -> dict:
    ids = [str(r["id"]) for r in _installed(prefecture)]
    return {"manhole_ids": ids, "p25_minutes": 80, "p75_minutes": 170, "median_minutes": 110}


DURATIONS = {"entries": [_whole("千葉県"), _whole("栃木県")], "measured_on": "2026-11-23"}
AICHI_TRIPS = [
    ("小さな町", "/trip/x/", 2, "約10〜25分（駅前の2か所）"),
    ("豊橋", "/trip/toyohashi/", 4, "約1時間40分〜3時間半"),
]


def _page(prefecture: str, slug: str, with_durations: bool = True) -> tuple[str, str, str]:
    rs = [r for r in records if r.get("prefecture") == prefecture]
    page = PREF.build_page(
        prefecture, slug, rs, rankings.get(prefecture), pokemon, trivia.get(prefecture),
        durations=DURATIONS if with_durations else None,
        trips=(AICHI_TRIPS if prefecture == "愛知県" else None) if with_durations else None,
    )
    title = html.unescape(re.search(r"<title>(.*?)</title>", page, re.S).group(1))
    desc = html.unescape(re.search(r'name="description" content="(.*?)"', page, re.S).group(1))
    return page, title, desc


class DurationTitleTest(unittest.TestCase):
    def test_whole_prefecture_duration_in_title_and_description(self) -> None:
        for prefecture, slug in [("千葉県", "chiba"), ("栃木県", "tochigi")]:
            with self.subTest(prefecture=prefecture):
                page, title, desc = _page(prefecture, slug)
                self.assertRegex(title, rf"^{prefecture[:2]}のポケふた\d+枚｜.+?を1日で回る所要時間・地図｜")
                self.assertRegex(desc, r"^.+?の\d+枚は、訪れた人の記録では約1時間20分〜2時間50分で回れます。")
                # 本文の「1日で回るには」と同じ時間を出している
                self.assertIn("1時間20分〜2時間50分", page.split("</head>", 1)[1])

    def test_partial_area_duration_for_aichi(self) -> None:
        _, title, desc = _page("愛知県", "aichi")
        # 一部の地点だけの目安（「（駅前の2か所）」付き）は飛ばして、豊橋を使う
        self.assertRegex(title, r"^愛知のポケふた\d+枚｜豊橋4枚を回る所要時間・地図｜")
        self.assertTrue(desc.startswith("豊橋の4枚は、訪れた人の記録では約1時間40分〜3時間半で回れます。"), desc)

    def test_planned_manhole_does_not_reuse_the_installed_count(self) -> None:
        # 設置予定の蓋が1枚あると、県の枚数（5）と集計の地点数（4）が合わない
        rs = [r for r in records if r.get("prefecture") == "千葉県"]
        planned = {**rs[0], "id": "99999", "installed": False}
        page = PREF.build_page(
            "千葉県", "chiba", rs + [planned], rankings.get("千葉県"), pokemon, trivia.get("千葉県"),
            durations=DURATIONS, trips=None,
        )
        title = html.unescape(re.search(r"<title>(.*?)</title>", page, re.S).group(1))
        desc = html.unescape(re.search(r'name="description" content="(.*?)"', page, re.S).group(1))
        self.assertNotIn("所要時間", title)
        self.assertNotIn("訪れた人の記録では", desc)

    def test_og_title_follows(self) -> None:
        page, title, _ = _page("千葉県", "chiba")
        og = html.unescape(re.search(r'property="og:title" content="(.*?)"', page).group(1))
        self.assertTrue(title.startswith(og))

    def test_other_prefectures_unchanged(self) -> None:
        for prefecture, slug in [("茨城県", "ibaraki"), ("京都府", "kyoto")]:
            with self.subTest(prefecture=prefecture):
                _, title, desc = _page(prefecture, slug)
                self.assertNotIn("所要時間", title)
                self.assertNotIn("訪れた人の記録では", desc)

    def test_no_durations_keeps_the_old_title(self) -> None:
        _, title, desc = _page("千葉県", "chiba", with_durations=False)
        self.assertNotIn("所要時間", title)
        self.assertNotIn("訪れた人の記録では", desc)


if __name__ == "__main__":
    unittest.main()
