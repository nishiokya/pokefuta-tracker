import unittest

from apps.scraper.manhole_titles import build_title_context, compute_titles

MASTER = {
    "vocabulary": {
        "only_in_city": {"enabled": True, "emoji": "🏘", "label": "{city}で唯一のポケふた",
                         "hashtag": "#ご当地ポケふた", "priority": 60},
    },
    "islands": [], "lakes": [], "heritages": [], "manholes": {},
}


def _titles(record, others):
    ctx = build_title_context([record] + others, MASTER)
    return [t["label"] for t in compute_titles(record, ctx, nc50=1, nc100=1) if t["key"] == "only_in_city"]


class OneCharCityLabelTest(unittest.TestCase):
    # 同じ県に別の自治体の蓋を置き、県で唯一（only_in_pref）にならないようにする
    other = {"id": "2", "prefecture": "沖縄県", "city": "那覇", "address": "沖縄県那覇市泉崎1", "lat": 26.2, "lng": 127.7, "status": "active"}

    def test_one_char_city_gets_suffix_from_address(self):
        rec = {"id": "1", "prefecture": "沖縄県", "city": "東", "address": "沖縄県東村平良550-23", "lat": 26.6, "lng": 128.1, "status": "active"}
        self.assertEqual(_titles(rec, [self.other]), ["東村で唯一のポケふた"])

    def test_longer_city_keeps_short_name(self):
        rec = {"id": "1", "prefecture": "沖縄県", "city": "北大東", "address": "沖縄県北大東村南", "lat": 25.9, "lng": 131.3, "status": "active"}
        self.assertEqual(_titles(rec, [self.other]), ["北大東で唯一のポケふた"])


if __name__ == "__main__":
    unittest.main()
