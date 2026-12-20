"""楽天トラベル（宿・レンタカー）と楽天ブックス（ポケモンのぬいぐるみ）のアフィリエイトリンク。

楽天トラベルは /trip/ と /municipalities/（PC だけ写真つきのカード card_html を /trip/ と県ページにも）、楽天ブックスはポケモンのページ（日本語、アクセスの多いものだけ。
dataset/pokemon_plush_links.json）で使う。リンク形式・ID は /trip/ 一覧の既存リンク（#904）と同じ。
"""

from __future__ import annotations

from urllib.parse import quote
from xml.sax.saxutils import escape

AFFILIATE_ID = "59e54b6b.42820fd9.59e54b6c.866c5f88"
# 楽天アフィリエイトのテキストリンク生成ツールが付ける表示パラメータ。
LINK_SUFFIX = "&link_type=text&ut=eyJwYWdlIjoidXJsIiwidHlwZSI6InRleHQiLCJjb2wiOjF9"

HOTEL_JAPAN_URL = "https://travel.rakuten.co.jp/yado/japan.html"
CAR_TOP_URL = "https://travel.rakuten.co.jp/cars/"

# 楽天レンタカーの県別ページは /cars/area/<地方>/<県>/。2026-11 にトップの地図から取った。
# 北海道・沖縄には県別ページが無く、地方ページ（travel.rakuten.co.jp/cars/area/<県>/）だけ。
CAR_REGIONS = {
    **dict.fromkeys(("aomori", "iwate", "miyagi", "akita", "yamagata", "fukushima"), "tohoku"),
    **dict.fromkeys(("ibaraki", "tochigi", "gunma", "saitama", "chiba", "tokyo", "kanagawa"), "kanto"),
    **dict.fromkeys(
        ("niigata", "toyama", "ishikawa", "fukui", "yamanashi", "nagano", "gifu", "shizuoka", "aichi"),
        "chubu",
    ),
    **dict.fromkeys(("mie", "shiga", "kyoto", "osaka", "hyogo", "nara", "wakayama"), "kinki"),
    **dict.fromkeys(
        ("tottori", "shimane", "okayama", "hiroshima", "yamaguchi", "tokushima", "kagawa", "ehime", "kochi"),
        "chu-shikoku",
    ),
    **dict.fromkeys(
        ("fukuoka", "saga", "nagasaki", "kumamoto", "oita", "miyazaki", "kagoshima"), "kyushu"
    ),
}

# 宿は県より狭い楽天トラベルの地区（/yado/<県>/<地区>.html）へ送る。地区は市町村と1対1ではないので、
# 宿の地名がその地区のページに出てくることを確かめて手で対応させる（2026-11-24）。
# 載っていない旅のエリア・市町村は県の宿ページへ。
TRIP_HOTEL_AREAS = {
    "higashiosaka": "osaka/toubu",
    "tokorozawa": "saitama/tokorozawa",
    "ikaruga": "nara/hokubu",  # 法隆寺周辺の宿はこの地区
    "yokohama": "kanagawa/yokohama",
    "machida": "tokyo/nishi",
    "katori": "chiba/choshi",  # 佐原の宿はこの地区
    "noto": "ishikawa/noto",
    "ibusuki": "kagoshima/nansatsu",
    "shimonoseki": "yamaguchi/shimonoseki",
    "dazaifu": "fukuoka/fukuoka",
    "saga": "saga/saga",
    "toyama": "toyama/toyama",
    "uji": "kyoto/nannbu",
    "ojiya": "niigata/kita",  # 小千谷を含む地区が無いので、隣の長岡の地区
    "ogasawara": "tokyo/Ogasawara",
    "awaji": "hyogo/awaji",
    "naruto": "tokushima/tokushima",
    "utsunomiya": "tochigi/utsunomiya",
    "koka": "shiga/shigaraki",
    "kurashiki": "okayama/kurashiki",
    "toyohashi": "aichi/mikawawan",
    "kyoto": "kyoto/shi",
    "kitakyushu": "fukuoka/kitakyusyu",
}
# キーは市町村ページのパス（/municipalities/<県>/<市>/）
MUNICIPALITY_HOTEL_AREAS = {
    "aichi/toyohashi": "aichi/mikawawan",
    "fukuoka/dazaifu": "fukuoka/fukuoka",
    "fukuoka/kitakyushu": "fukuoka/kitakyusyu",
    "kyoto/kyoto": "kyoto/shi",
    "kyoto/uji": "kyoto/nannbu",
    "shiga/koka": "shiga/shigaraki",
    "tokyo/machida": "tokyo/nishi",
    "tokyo/ogasawara": "tokyo/Ogasawara",
}
# 本土のレンタカーが旅の役に立たないところ（船で渡る島）。レンタカーのボタンを出さない。
NO_CAR_TRIPS = {"ogasawara"}
NO_CAR_MUNICIPALITIES = {"tokyo/ogasawara"}

CSS = """
    .rakuten-affiliate { margin: 22px 0; padding: 12px 14px; border: 1px solid #ece4d7; border-radius: 14px;
      background: rgba(255, 255, 255, .42); }
    .rakuten-affiliate small { color: #62564a; font-size: .72rem; letter-spacing: .08em; }
    .rakuten-affiliate p { margin: 2px 0 8px; font-size: .9rem; }
    .rakuten-affiliate-links { display: flex; flex-wrap: wrap; gap: 8px; }
    .rakuten-affiliate-links a { padding: 8px 12px; border-radius: 999px; background: #bf0000; color: #fff;
      font-size: .88rem; font-weight: 800; text-decoration: none; }
    /* ぬいぐるみ（楽天ブックス）の枠は写真の段の中に置くので、宿・レンタカーの枠より小さい文字にする */
    .rakuten-affiliate--plush { padding: 10px 12px; }
    .rakuten-affiliate--plush small { font-size: .66rem; }
    .rakuten-affiliate--plush p { margin: 0 0 6px; font-size: .8rem; }
    .rakuten-affiliate--plush .rakuten-affiliate-links a { padding: 6px 10px; font-size: .76rem; }
"""

# PC（701px 以上）だけに出す写真つきのカード。スマホは今までどおり block_html の文字の枠（または何も出さない）。
# 横幅のある PC は旅の計画を立てる人が多く（/trip/ の楽天のクリック率は PC 0.65%・スマホ 0.34%、2026-11〜12）、
# 大きめに出しても本文の邪魔になりにくい。
CARD_CSS = """
    .rakuten-card { display: none; }
    @media (min-width: 701px) {
      .rakuten-card { display: grid; grid-template-columns: 148px minmax(0, 1fr); gap: 22px; align-items: center;
        margin: 22px 0; padding: 20px 24px; border: 1px solid #ecd9cf; border-radius: 20px;
        background: linear-gradient(120deg, #fffaf0 0%, #fff3ef 100%); box-shadow: 0 10px 24px rgba(77,56,30,.07); }
      .rakuten-card-photo { display: block; width: 148px; aspect-ratio: 1; overflow: hidden; border-radius: 50%;
        border: 4px solid white; box-shadow: 0 6px 16px rgba(77,56,30,.16); background: #e9e3d6; }
      .rakuten-card-photo img { display: block; width: 100%; height: 100%; object-fit: cover; }
      .rakuten-card small { color: #62564a; font-size: .72rem; letter-spacing: .08em; }
      .rakuten-card .rakuten-card-title { margin: 2px 0 6px; color: #201b16; font-size: 1.25rem; font-weight: 850; }
      .rakuten-card p:not(.rakuten-card-title) { margin: 0 0 14px; color: #4b4037; font-size: .92rem; }
      .rakuten-card-links { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 320px)); gap: 10px; }
      .rakuten-card-links a { display: grid; gap: 2px; padding: 12px 16px; border-radius: 14px; background: #bf0000;
        color: #fff; text-decoration: none; box-shadow: 0 4px 10px rgba(191,0,0,.18); }
      .rakuten-card-links a:hover { background: #a30000; }
      .rakuten-card-links b { font-size: 1rem; font-weight: 850; }
      .rakuten-card-links span { font-size: .78rem; opacity: .9; }
      /* カードを出す PC では、同じリンクの文字の枠は出さない */
      .rakuten-affiliate--sp { display: none; }
    }
"""


def link(url: str) -> str:
    return f"https://hb.afl.rakuten.co.jp/hgc/{AFFILIATE_ID}/_RTLink159064?pc={quote(url, safe='')}{LINK_SUFFIX}"


def books_search_url(query: str) -> str:
    """楽天ブックスの検索結果。楽天市場より転売・非公式品が混ざりにくい（楽天の直販）。"""
    return f"https://books.rakuten.co.jp/search?sitem={quote(query, safe='')}"


def hotel_url(pref_slug: str, area: str = "") -> str:
    if area:
        return f"https://travel.rakuten.co.jp/yado/{area}.html"
    return f"https://travel.rakuten.co.jp/yado/{pref_slug}/"


def car_url(pref_slug: str) -> str:
    region = CAR_REGIONS.get(pref_slug)
    if region:
        return f"https://cars.travel.rakuten.co.jp/cars/area/{region}/{pref_slug}/"
    if pref_slug in ("hokkaido", "okinawa"):
        return f"https://travel.rakuten.co.jp/cars/area/{pref_slug}/"
    return CAR_TOP_URL


def _links(pref_slug: str, prefecture: str, hotel_area: str, place: str, car: bool) -> list[tuple[str, str, str]]:
    """(destination, 楽天のURL, 地名つきのラベル)。宿は地区（hotel_area）があればそこへ、無ければ県、県も無ければ全国。"""
    where = prefecture or "旅先"
    hotel = hotel_url(pref_slug, hotel_area) if pref_slug else HOTEL_JAPAN_URL
    hotel_where = place if hotel_area and place else where
    links = [
        ("rakuten_hotel", hotel, f"{hotel_where}の宿を探す"),
        ("rakuten_rental_car", car_url(pref_slug) if pref_slug else CAR_TOP_URL, f"{where}のレンタカーを探す"),
    ]
    return links[: 2 if car else 1]


def _attrs(url: str, event: str, surface: str, destination: str) -> str:
    return (
        f'href="{escape(link(url), {chr(34): "&quot;"})}" target="_blank" rel="nofollow sponsored noopener" '
        f'data-track="{escape(event)}" data-surface="{escape(surface)}" data-destination="{destination}"'
    )


def block_html(
    lead: str,
    *,
    event: str,
    surface: str,
    prefecture: str = "",
    pref_slug: str = "",
    hotel_area: str = "",
    place: str = "",
    car: bool = True,
    sp_only: bool = False,
) -> str:
    """「広告・楽天トラベル」の枠。県が分かればその県の宿・レンタカー、無ければ全国。

    hotel_area（楽天の地区）があれば、宿だけはその地区へ送り、ボタンの地名を place にする。
    sp_only: 同じページに PC 用の card_html を置くとき。PC（701px 以上）ではこの枠を隠す（CARD_CSS が要る）。
    """
    items = "".join(
        f"<a {_attrs(url, event, surface, destination)}>{escape(label)}</a>"
        for destination, url, label in _links(pref_slug, prefecture, hotel_area, place, car)
    )
    cls = "rakuten-affiliate rakuten-affiliate--sp" if sp_only else "rakuten-affiliate"
    return (
        f'<aside class="{cls}" aria-label="広告">'
        f"<small>広告・楽天トラベル</small><p>{escape(lead)}</p>"
        f'<div class="rakuten-affiliate-links">{items}</div></aside>'
    )


CARD_SUBTEXT = {
    "rakuten_hotel": "泊まりで回るなら",
    "rakuten_rental_car": "駅から離れたふたも回りやすく",
}


def card_html(
    heading: str,
    text: str,
    *,
    event: str,
    surface: str,
    prefecture: str,
    pref_slug: str,
    image_url: str = "",
    image_alt: str = "",
    hotel_area: str = "",
    place: str = "",
    car: bool = True,
) -> str:
    """PC だけに出す「広告・楽天トラベル」の写真つきカード（CARD_CSS が要る）。写真はそのエリアの蓋（自前の画像）。
    楽天の画像は使わない。リンク先・計測は block_html と同じで、surface だけ分けて GA4 でカードと文字の枠を比べる。"""
    photo = (
        f'<span class="rakuten-card-photo"><img src="{escape(image_url, {chr(34): "&quot;"})}" '
        f'alt="{escape(image_alt, {chr(34): "&quot;"})}" loading="lazy" decoding="async" width="148" height="148"></span>'
        if image_url else '<span class="rakuten-card-photo" aria-hidden="true"></span>'
    )
    items = "".join(
        f"<a {_attrs(url, event, surface, destination)}><b>{escape(label)}</b>"
        f"<span>{escape(CARD_SUBTEXT[destination])}・楽天トラベル</span></a>"
        for destination, url, label in _links(pref_slug, prefecture, hotel_area, place, car)
    )
    return (
        '<aside class="rakuten-card" aria-label="広告">'
        f"{photo}<div><small>広告・楽天トラベル</small><p class='rakuten-card-title'>{escape(heading)}</p><p>{escape(text)}</p>"
        f'<div class="rakuten-card-links">{items}</div></div></aside>'
    )
