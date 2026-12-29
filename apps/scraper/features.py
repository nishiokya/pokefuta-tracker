"""特集（/features/）のデータ読み込み。

特集は dataset/features/<slug>.json に1本1ファイルで手書きする。新しい特集はファイルを足すだけで、
/features/<slug>/ のページ・/features/ の一覧・sitemap に載る。
highlight_until までの間は /summary/ の上の方にも出す（新作の告知など、期間のある話題向け）。

特集を足したら `python3 apps/scraper/features.py` で、載せた蓋とグループ（県・市町村）が合っているかを確かめる
（同じ確認は test_generate_feature_pages でも毎回走る）。

書式:
    slug             URL に使う英小文字・数字・ハイフン（ファイル名と同じにする）
    title            見出し（h1）
    published        公開日 YYYY-MM-DD。これより前は出さない。一覧は新しい順
    highlight_until  任意。この日まで /summary/ に出す
    prefecture       任意。県ページへの導線と地図の計測に使う
    theme            任意。true にすると、県や回をまたいで蓋を集める特集（例: ポケモン公園）。
                     ふつうの特集は1枚の蓋を1本にしか載せない（ID の書き間違いを拾うため）が、theme の特集は
                     ほかの特集と同じ蓋を載せてよい
    kicker / lead / description  任意。見出しの上の札・導入文・meta description
    date_label       任意。published の日付に添える言葉（既定「公開」）。過去の新作をあとから特集にするときは
                     published をお披露目の日にして「お披露目」とする（このときは記事の公開日として扱わない）
    date_text        任意。日まで分からないときの表示（例「2018年12月」）。published は並び順にだけ使う
    manholes         [{"id": "487", "note": "ひとこと"}] 並べた順に出す。お披露目直後で公式サイトにまだ蓋が無いときは
                     [] にして、設置場所は sections に書く（蓋の一覧・地図・見どころは出さない）。id が付いたら足す
    links            任意。[{"text": ..., "href": "/..." か "https://...", "external": true}]
    sections         任意。[{"heading": "見出し", "body": "本文（空行で段落を分ける）"}] 見どころの下に出す
                     本文は <slug>.html に HTML で書いてもよい（そのときは sections は書かない）。
                     書き方と使えるタグは dataset/features/README.md
    pokemon          任意。["eevee", ...] その特集の主役のポケモン（ポケモンのページの slug）。日本語のポケモンのページの
                     上に特集へのリンクを出す（「ポケふた イーブイ」で探す人を指宿の9枚へ。2026-12-29）
    timeline         任意。[{"when": "2026年10月16日", "date": "2026-10-16"（任意）, "text": "お披露目式"}]
                     お披露目・設置予定などを見出しの直後に出す
    timeline_heading 任意。timeline の見出し（既定「お披露目と設置」。ポケモン公園の特集は「開園の順番」）
    news             任意。[{"title": 記事名, "source": 媒体名, "href": "https://...", "date": "2026-10-16"（任意）}]
                     公式発表・報道。並べた順に出す（公式を先に）。<slug>.html の <section id="news"> に
                     HTML で書いてもよい（そのときは news は書かない。書き方は dataset/features/README.md）
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from html import escape
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FEATURES_DIR = ROOT / "dataset" / "features"
FEATURES_BASE = "/features/"
_OPTIONAL_TEXT_KEYS = ("prefecture", "kicker", "lead", "description", "date_label", "date_text", "timeline_heading")
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
JST = timezone(timedelta(hours=9))


def _today_jst() -> date:
    # Actions は UTC で動くので、日付の切り替わりは日本時間で見る
    return datetime.now(JST).date()


def feature_path(feature: dict) -> str:
    return f"{FEATURES_BASE}{feature['slug']}/"


def date_label(feature: dict) -> str:
    return feature.get("date_label") or "公開"


def article_date(feature: dict) -> str | None:
    """構造化データの datePublished に使える日付。published が記事の公開日のときだけ返す。"""
    return feature["published"] if not feature.get("date_label") else None


def _nonempty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _optional_date(value: object) -> bool:
    return value is None or (isinstance(value, str) and bool(_DATE_RE.match(value)))


def _valid(entry: object, name: str) -> bool:
    if not isinstance(entry, dict):
        return False
    slug = entry.get("slug")
    return (
        isinstance(slug, str) and bool(_SLUG_RE.match(slug)) and slug == name
        and isinstance(entry.get("title"), str) and bool(entry["title"])
        and isinstance(entry.get("published"), str) and bool(_DATE_RE.match(entry["published"]))
        and (entry.get("highlight_until") is None
             or (isinstance(entry["highlight_until"], str) and bool(_DATE_RE.match(entry["highlight_until"]))))
        # body_html は <slug>.html を検査した結果だけが入る。JSON に直接書くと検査を素通りするので断る
        and "body_html" not in entry
        and isinstance(entry.get("theme", False), bool)
        and isinstance(entry.get("manholes"), list)
        and all(
            isinstance(m, dict) and isinstance(m.get("id"), (str, int)) and str(m["id"]).strip()
            and isinstance(m.get("note", ""), str)
            for m in entry["manholes"]
        )
        # 任意の項目も型が違えば飛ばす（そのまま描くとデプロイが TypeError で止まる）
        and all(isinstance(entry.get(key, ""), str) for key in _OPTIONAL_TEXT_KEYS)
        and isinstance(entry.get("sections", []), list)
        and all(
            isinstance(sec, dict) and isinstance(sec.get("heading"), str) and sec["heading"]
            and isinstance(sec.get("body"), str) and sec["body"]
            for sec in entry.get("sections", [])
        )
        and isinstance(entry.get("timeline", []), list)
        and all(
            isinstance(item, dict) and _nonempty_str(item.get("when")) and _nonempty_str(item.get("text"))
            and _optional_date(item.get("date"))
            for item in entry.get("timeline", [])
        )
        and isinstance(entry.get("news", []), list)
        and all(
            isinstance(item, dict) and _nonempty_str(item.get("title")) and _nonempty_str(item.get("source"))
            and _nonempty_str(item.get("href")) and item["href"].startswith("https://")
            and _optional_date(item.get("date"))
            for item in entry.get("news", [])
        )
        and isinstance(entry.get("links", []), list)
        and all(
            isinstance(link, dict) and isinstance(link.get("text"), str)
            and isinstance(link.get("href"), str) and isinstance(link.get("external", False), bool)
            for link in entry.get("links", [])
        )
    )


def _safe_href(href: str) -> bool:
    # "/\" はブラウザが "//" と同じに読んで別のサイトへ飛ぶので、\ ごと断る
    return "\\" not in href and (
        href.startswith("https://") or (href.startswith("/") and not href.startswith("//"))
    )


# 本文の HTML で使えるタグ。ここに無いタグ・属性は通さない（同じドメインでログインを扱うので、
# <script> や onclick が入ると利用者のログインを盗めてしまう）
BODY_TAGS = {
    "section", "h2", "h3", "p", "ul", "ol", "li", "a", "strong", "em", "br",
    "table", "thead", "tbody", "tr", "th", "td",
}
# ニュースの節（<section id="news">）で使えるタグ。記事ごとに <li><a>見出し</a><small>媒体・<time></small></li>
NEWS_TAGS = {"section", "h2", "ul", "li", "a", "small", "time"}
NEWS_HEADING = "公式発表・ニュース"
_ALLOWED_ATTRS = {("a", "href"), ("time", "datetime"), ("section", "id")}
_VOID_TAGS = {"br"}
# 文字を直接書けないタグ（<p> や <li> で包む）
_NO_TEXT_TAGS = {"section", "ul", "ol", "table", "thead", "tbody", "tr"}


def _format_date(value: str) -> str:
    year, month, day = value.split("-")
    return f"{int(year)}年{int(month)}月{int(day)}日"


class _BodyParser(HTMLParser):
    """本文の HTML を読み、許したタグだけで組み直す。問題は「何行目: 何がだめか」で集める。

    <section id="news"> はページに直接出さず、記事の一覧（JSON の news と同じ形）にして返す。
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.problems: list[str] = []
        self.stack: list[str] = []
        self.sections = 0
        self.expect_h2 = False
        self.in_news = False
        self.news_sections = 0
        self.news: list[dict] = []
        self.news_heading = ""
        self.item: dict | None = None

    def _problem(self, text: str) -> None:
        self.problems.append(f"{self.getpos()[0]}行目: {text}")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        allowed = NEWS_TAGS if self.in_news else BODY_TAGS
        if tag not in BODY_TAGS | NEWS_TAGS:
            self._problem(f"<{tag}> は使えない")
            return
        if tag not in allowed:
            where = "ニュースの節" if self.in_news else "ニュースの節（<section id=\"news\">）の外"
            self._problem(f"{where}では <{tag}> は使えない")
            return
        values: dict[str, str] = {}
        for name, value in attrs:
            if (tag, name) in _ALLOWED_ATTRS:
                values[name] = value or ""
            else:
                self._problem(f"<{tag}> の {name} 属性は使えない")
        if tag == "section":
            if self.stack:
                self._problem("<section> は一番外側に並べる（中に入れない）")
            self.expect_h2 = True
            if "id" in values:
                if values["id"] != "news":
                    self._problem(f'<section> の id は "news" だけ（ニュースの節）。"{values["id"]}" は使えない')
                self.news_sections += 1
                if self.news_sections > 1:
                    self._problem('<section id="news"> は1つだけ')
                self.in_news = True
            else:
                self.sections += 1
                self.out.append(f'<section class="feature-section" aria-labelledby="section-{self.sections}-heading">')
        else:
            if not self.stack:
                self._problem(f"<{tag}> が <section> の外にある")
            elif tag == "h2" and not self.expect_h2:
                self._problem("<h2> は <section> の最初に1つだけ")
            elif tag != "h2" and self.expect_h2:
                self._problem("<section> は <h2> の見出しから始める")
            self.expect_h2 = False
            if self.in_news:
                self._news_start(tag, values)
            elif tag == "h2":
                self.out.append(f'<h2 id="section-{self.sections}-heading">')
            elif tag == "a":
                href = values.get("href", "")
                if not _safe_href(href):
                    self._problem(f'<a href="{href}"> のリンク先は https:// か / で始める')
                    href = ""
                external = href.startswith("https://")
                self.out.append(
                    f'<a href="{escape(href)}"'
                    + (' target="_blank" rel="noopener noreferrer"' if external else "") + ">"
                )
            else:
                self.out.append(f"<{tag}>")
        if tag not in _VOID_TAGS:
            self.stack.append(tag)

    def _news_start(self, tag: str, values: dict[str, str]) -> None:
        in_li = "li" in self.stack
        if tag == "li":
            if self.stack[-1] != "ul":
                self._problem("<li> は <ul> の中に書く")
            self.item = {"title": "", "source": "", "href": None, "date": None, "when": "", "line": self.getpos()[0]}
        elif tag in ("a", "small", "time") and not in_li:
            self._problem(f"<{tag}> は <li> の中に書く")
        elif tag == "ul" and self.stack[-1] != "section":
            self._problem("<ul> は <section> のすぐ中に書く")
        if self.item is None:
            return
        if tag == "a":
            if self.item["href"] is not None:
                self._problem("1つの <li> に <a> は1つだけ（記事1本に1つ）")
            self.item["href"] = values.get("href", "")
        elif tag == "time":
            if self.item["date"] is not None:
                self._problem("1つの <li> に <time> は1つだけ")
            self.item["date"] = values.get("datetime", "")

    def _news_end_item(self) -> None:
        item, self.item = self.item, None
        if item is None:
            return
        line = item["line"]
        href = item["href"] or ""
        title = item["title"].strip()
        source = item["source"].strip().rstrip("・").strip()
        if not href.startswith("https://") or "\\" in href:
            self.problems.append(f'{line}行目: 記事のリンク <a href="{href}"> は https:// で始める')
        if not title:
            self.problems.append(f"{line}行目: <a> の中に記事の見出しを書く")
        if not source:
            self.problems.append(f"{line}行目: <small> の中に媒体名を書く（例 <small>琉球新報・<time ...></small>）")
        news = {"title": title, "source": source, "href": href}
        if item["date"] is not None:
            date_value = item["date"]
            if not _DATE_RE.match(date_value):
                self.problems.append(f'{line}行目: <time datetime="{date_value}"> は 2026-10-16 の形で書く')
            elif item["when"].strip() != _format_date(date_value):
                self.problems.append(
                    f'{line}行目: <time> の表示「{item["when"].strip()}」が datetime と合わない'
                    f"（{_format_date(date_value)} と書く）"
                )
            news["date"] = date_value
        self.news.append(news)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # <br/> のような書き方
        self.handle_starttag(tag, attrs)
        if tag in BODY_TAGS and tag not in _VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag not in BODY_TAGS | NEWS_TAGS or tag in _VOID_TAGS:
            return
        if not self.stack or self.stack[-1] != tag:
            opened = f"（いま閉じるのは </{self.stack[-1]}>）" if self.stack else ""
            self._problem(f"</{tag}> の閉じ方が合わない{opened}")
            if tag not in self.stack:
                return
            while self.stack[-1] != tag:
                closed = self.stack.pop()
                if not self.in_news:
                    self.out.append(f"</{closed}>")
        self.stack.pop()
        if self.expect_h2 and tag == "section":
            self._problem("<section> に <h2> の見出しが無い")
            self.expect_h2 = False
        if self.in_news:
            if tag == "li":
                self._news_end_item()
            elif tag == "section":
                if self.news_heading.strip() != NEWS_HEADING:
                    self._problem(f"ニュースの節の見出しは <h2>{NEWS_HEADING}</h2> にする")
                if not self.news:
                    self._problem("ニュースの節に記事が1つも無い")
                self.in_news = False
            return
        self.out.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self.in_news:
            self._news_data(data)
            return
        if not data.strip():
            self.out.append(data)
            return
        if not self.stack:
            self._problem(f"文字「{data.strip()[:10]}」が <section> の外にある")
        elif self.stack[-1] in _NO_TEXT_TAGS:
            self._problem(f"文字「{data.strip()[:10]}」は <p> や <li> などの中に書く")
        self.out.append(escape(data, quote=False))

    def _news_data(self, data: str) -> None:
        top = self.stack[-1] if self.stack else ""
        if top == "h2":
            self.news_heading += data
        elif self.item is not None and top == "time":
            self.item["when"] += data
        elif self.item is not None and "a" in self.stack:
            self.item["title"] += data
        elif self.item is not None and "small" in self.stack:
            self.item["source"] += data
        elif data.strip():
            self._problem(f"文字「{data.strip()[:10]}」は <a>（見出し）か <small>（媒体名）の中に書く")

    def handle_comment(self, data: str) -> None:
        # <!-- メモ --> は書いてよい。ページには出さない
        pass

    def handle_decl(self, decl: str) -> None:
        self._problem("<!DOCTYPE> などは書かない（本文の部分だけを書く）")

    def unknown_decl(self, data: str) -> None:
        self._problem("<![...]> は使えない")

    def handle_pi(self, data: str) -> None:
        self._problem("<?...> は使えない")


def parse_body(text: str) -> tuple[str, list[dict] | None, list[str]]:
    """<slug>.html を (本文の HTML, ニュースの一覧, 問題の一覧) にする。問題があればその特集は出さない。

    ニュースの節（<section id="news">）が無ければニュースの一覧は None（JSON の news を使う）。
    """
    parser = _BodyParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception as exc:  # noqa: BLE001
        # HTMLParser は "<![foo]>" のような崩れた宣言で例外を投げる（3.11 は AssertionError、3.9 は
        # NotImplementedError と版で違う）。デプロイを止めずに問題として返す
        return "", None, [*parser.problems, f"{parser.getpos()[0]}行目: HTML として読めない（{exc}）"]
    problems = parser.problems
    if parser.stack:
        problems.append(f"最後まで閉じていないタグがある: {' '.join(f'<{t}>' for t in parser.stack)}")
    if not parser.sections and not parser.news_sections:
        problems.append("<section> が1つも無い")
    return "".join(parser.out).strip(), parser.news if parser.news_sections else None, problems


def parse_body_html(text: str) -> tuple[str, list[str]]:
    """本文の HTML を (ページに出す HTML, 問題の一覧) にする。"""
    body, _, problems = parse_body(text)
    return body, problems


def _doubled(entry: object, body: str, news: list[dict] | None) -> list[str]:
    """本文・ニュースを JSON と .html の両方に書いていないか。ニュースだけの .html なら本文は JSON のままでよい。"""
    if not isinstance(entry, dict):
        return []
    found = []
    if body and entry.get("sections"):
        found.append("sections")
    if news is not None and entry.get("news"):
        found.append("news")
    return found


def check_body_files(features_dir: Path = DEFAULT_FEATURES_DIR) -> list[str]:
    """dataset/features/*.html の書き方の問題を文章で返す（無ければ空）。"""
    problems: list[str] = []
    for path in sorted(features_dir.glob("*.html")) if features_dir.exists() else []:
        json_path = path.with_suffix(".json")
        if not json_path.exists():
            problems.append(f"{path.name}: 同じ名前の {json_path.name} が無い")
            continue
        try:
            entry = json.loads(json_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            entry = {}
        body, news, found = parse_body(path.read_text(encoding="utf-8"))
        for key in _doubled(entry, body, news):
            problems.append(f"{path.name}: {json_path.name} にも {key} がある。どちらか一方に書く")
        problems.extend(f"{path.name} {p}" for p in found)
    return problems


def safe_links(feature: dict) -> list[dict]:
    return [
        link for link in feature.get("links", []) or []
        if isinstance(link, dict) and link.get("text")
        and str(link.get("href", "")).startswith(("/", "https://"))
        and not str(link.get("href", "")).startswith("//")
    ]


def load_features(
    records_by_id: dict[str, dict],
    features_dir: Path = DEFAULT_FEATURES_DIR,
    today: date | None = None,
) -> list[dict]:
    """公開日を過ぎた特集を新しい順に返す。各特集の "records" に蓋のレコードを並べた順で入れる。

    書式が崩れている・載せた蓋がデータに無い特集は、壊れたページを出さないよう丸ごと飛ばす。
    """
    today_iso = (today or _today_jst()).isoformat()
    features = []
    for path in sorted(features_dir.glob("*.json")) if features_dir.exists() else []:
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            print(f"[features] WARNING: 読めないので飛ばす: {path.name} ({exc})", file=sys.stderr)
            continue
        if not _valid(entry, path.stem):
            print(f"[features] WARNING: 書式が違うので飛ばす: {path.name}", file=sys.stderr)
            continue
        if entry["published"] > today_iso:
            continue
        ids = [str(m["id"]).strip() for m in entry["manholes"]]
        missing = [mid for mid in ids if mid not in records_by_id]
        if missing:
            print(f"[features] WARNING: 蓋が見つからないので飛ばす: {path.name} {missing}", file=sys.stderr)
            continue
        body_path = path.with_suffix(".html")
        if body_path.exists():
            body, news, problems = parse_body(body_path.read_text(encoding="utf-8"))
            doubled = _doubled(entry, body, news)
            if doubled:
                print(f"[features] WARNING: {'・'.join(doubled)} が {path.name} と {body_path.name} の両方にあるので飛ばす",
                      file=sys.stderr)
                continue
            if problems:
                print(f"[features] WARNING: {body_path.name} の書き方が違うので飛ばす: {problems}", file=sys.stderr)
                continue
            entry = {**entry, "body_html": body}
            if news is not None:
                entry["news"] = news
        features.append({**entry, "records": [records_by_id[mid] for mid in ids]})
    features.sort(key=lambda f: (f["published"], f["slug"]), reverse=True)
    return features


def highlighted(features: list[dict], today: date | None = None) -> list[dict]:
    """/summary/ に出す特集（highlight_until が今日以降）。"""
    today_iso = (today or _today_jst()).isoformat()
    return [f for f in features if f.get("highlight_until") and f["highlight_until"] >= today_iso]


def _fold_kana(text: str) -> str:
    """「金ヶ崎」と「金ケ崎」のような表記ゆれをそろえる。"""
    return text.replace("ヶ", "ケ").replace("ヵ", "カ").replace("ゑ", "え")


def _city_core(city: str) -> str:
    """「三重郡菰野町」「桑名市」「台東区上野」→「菰野」「桑名」「台東」。本文に出てくるかの照合用。"""
    core = _fold_kana(city).split("郡")[-1]
    for suffix in ("市", "町", "村", "区"):
        if suffix in core:
            core = core.split(suffix)[0]
            break
    return core


def check_feature_groups(features: list[dict], min_listed_ratio: float = 0.5) -> list[str]:
    """特集に載せた蓋とそのグループが合っているかの簡易チェック。問題を文章で返す（無ければ空）。

    - 特集の prefecture と蓋の県が違う
    - pokemon（任意）がポケモンのページの slug の配列になっていない
    - 同じ蓋が1つの特集に二重に入っている／別の特集にも入っている（theme の特集どうし・theme とふつうの特集は除く）
    - 導入文などに市町村名を並べている特集で、載せた蓋の市町村が本文に出てこない
      （半分以上の蓋の市町村が本文にある特集だけを「市町村を並べている」とみなす。全35市町村のような特集は対象外）
    """
    problems: list[str] = []
    owner: dict[str, str] = {}
    for f in features:
        slug, records = f["slug"], f["records"]
        pokemon = f.get("pokemon")
        if pokemon is not None and (
            not isinstance(pokemon, list)
            or not all(isinstance(p, str) and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", p) for p in pokemon)
        ):
            problems.append(f'{slug}: pokemon はポケモンのページの slug の配列で書く（例 ["eevee"]）')
        ids = [str(r.get("id")) for r in records]
        for mid in sorted({i for i in ids if ids.count(i) > 1}):
            problems.append(f"{slug}: 蓋 {mid} が二重に入っている")
        # theme の特集は県や回をまたいで集めるので、ほかの特集と同じ蓋が入るのが正しい
        for mid in () if f.get("theme") else dict.fromkeys(ids):
            if mid in owner:
                problems.append(f"{slug}: 蓋 {mid} は {owner[mid]} にも入っている")
            else:
                owner[mid] = slug
        pref = f.get("prefecture")
        if pref:
            for r in records:
                if r.get("prefecture") != pref:
                    problems.append(f"{slug}: 蓋 {r.get('id')} は{r.get('prefecture')}（特集は{pref}）")
        text = _fold_kana(" ".join(
            [f.get("title", ""), f.get("lead", ""), f.get("description", "")]
            + [t.get("text", "") for t in f.get("timeline", [])]
        ))
        cores = {str(r.get("id")): _city_core(str(r.get("city", ""))) for r in records}
        listed = [mid for mid, core in cores.items() if core and core in text]
        if cores and len(listed) / len(cores) >= min_listed_ratio:
            for mid, core in cores.items():
                if mid not in listed:
                    problems.append(f"{slug}: 蓋 {mid}（{core}）の市町村が本文に無い。ID の書き間違いかもしれない")
    return problems


if __name__ == "__main__":
    # 手元での確認用: python3 apps/scraper/features.py
    import argparse
    parser = argparse.ArgumentParser(description="特集の蓋とグループの簡易チェック")
    parser.add_argument("--manholes", type=Path, default=ROOT / "docs" / "pokefuta.ndjson")
    args = parser.parse_args()
    by_id: dict[str, dict] = {}
    for line in args.manholes.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            if rec.get("status", "active") == "active":
                by_id[str(rec.get("id", ""))] = {**by_id.get(str(rec.get("id", "")), {}), **rec}
    loaded = load_features(by_id, today=date(2099, 1, 1))
    found = check_body_files() + check_feature_groups(loaded)
    print(f"[features] {len(loaded)} 本の特集・{sum(len(f['records']) for f in loaded)} 枚を確認")
    for p in found:
        print("  NG", p)
    if not found:
        print("  OK 問題なし")
    raise SystemExit(1 if found else 0)
