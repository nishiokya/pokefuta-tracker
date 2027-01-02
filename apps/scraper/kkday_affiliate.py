"""KKday（台湾の旅行予約サイト）のアフィリエイトリンク。英語・繁体字のトップ・県・蓋の詳細だけに1本ずつ置く。

リンク先は KKday の検索結果で、県・詳細はその県名（周遊券・日帰りツアー・入場券・レンタカーが出る）、トップは JR PASS。
クリックは *_affiliate_click（destination=kkday）で、日本語ページの楽天と同じ名前・surface 違いで数える。
"""

from __future__ import annotations

from html import escape
from urllib.parse import quote

if __package__:
    from .affiliate_config import CONFIG, settings, attributes
else:
    from affiliate_config import CONFIG, settings, attributes

# KKpartners のサイト番号（ポケふた図鑑）。リンクに付く公開の値
CID = "29581"
LANGS = ("zh-TW", "en")

CSS = """
    .kkday-affiliate { margin: 22px 0; padding: 12px 14px; border: 1px solid #ece4d7; border-radius: 14px;
      background: rgba(255, 255, 255, .6); }
    .kkday-affiliate small { color: #62564a; font-size: .75rem; letter-spacing: .08em; }
    .kkday-affiliate p { margin: 2px 0 10px; font-size: .9rem; line-height: 1.6; }
    .kkday-affiliate a { display: inline-block; box-sizing: border-box; max-width: 100%; overflow-wrap: anywhere; padding: 10px 16px; border-radius: 999px; background: #0b7285;
      color: #fff; font-size: .9rem; font-weight: 800; text-decoration: none; }
"""


def search_url(query: str, lang: str) -> str:
    return f"https://www.kkday.com/{lang.lower()}/product/productlist/{quote(query, safe='')}?cid={CID}"


def short_pref(name: str) -> str:
    """「香川縣」→「香川」。KKday の商品名は県を付けないものが多い。北海道はそのまま。"""
    return name[:-1] if name.endswith(("縣", "府", "都")) else name


def block_html(lang: str, *, event: str, surface: str, pref: str = "", page: str = "") -> str:
    """KKday の広告枠。pref は表示言語の県名（無ければ全国）。対象外の言語では空文字。"""
    if lang not in LANGS:
        return ""
    policy = settings(page or (f"{lang}/prefectures" if pref else f"{lang}/top"))
    if not policy.get("enabled", True):
        return ""
    place = short_pref(pref) if lang == "zh-TW" else pref
    queries = CONFIG["kkday_queries_en" if lang == "en" else "kkday_queries"]
    url = search_url(policy.get("query", queries.get(pref, place)), lang)
    disclosure = "Advertisement" if lang == "en" else "廣告"
    sponsor = "Ad · KKday" if lang == "en" else "廣告・KKday"
    lead = policy["lead"].replace("{place}", place)
    label = policy["label"].replace("{place}", place)
    tracking = attributes(policy, surface, "kkday")
    return (
        f'<aside class="kkday-affiliate" aria-label="{disclosure}"><small>{sponsor}</small>'
        f"<p>{escape(lead)}</p>"
        f'<a href="{escape(url)}" target="_blank" rel="nofollow sponsored noopener" '
        f"{tracking} onclick=\"trackEvent('{event}',{{surface:'{surface}',destination:'kkday'}})\">{escape(label)}</a></aside>"
    )
