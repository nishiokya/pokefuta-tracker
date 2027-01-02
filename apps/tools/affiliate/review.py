"""k11 の日次点検。広告計測URLは踏まず、公開ページだけを確認してローカルに変更案を書く。"""
import argparse
from collections import Counter
from copy import deepcopy
from datetime import date, timedelta
import json
from pathlib import Path
import re
import subprocess
import time
import zlib
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


def targets(config, plush):
    for item in config["experiences"].values():
        if item.get("enabled", True):
            yield f'https://experiences.travel.rakuten.co.jp/experiences/{int(item["product_id"])}'
    for area in set(config["trip_hotels"].values()) | set(config["municipality_hotels"].values()):
        yield "https://travel.rakuten.co.jp/yado/" + quote(area) + ".html"
    for slug in [*config["car_regions"], "hokkaido", "okinawa"]:
        yield f"https://travel.rakuten.co.jp/yado/{quote(slug)}/"
        if slug in config["car_regions"]:
            yield f'https://cars.travel.rakuten.co.jp/cars/area/{quote(config["car_regions"][slug])}/{quote(slug)}/'
        else:
            yield f"https://travel.rakuten.co.jp/cars/area/{slug}/"
    for query in plush["links"].values():
        yield "https://books.rakuten.co.jp/search?sitem=" + quote(query, safe="")
    queries = {
        "zh-TW": set(config["kkday_queries"].values()),
        "en": set(config.get("kkday_queries_en", {}).values()),
    }
    for page, rule in list(config["defaults"].items()) + list(config["pages"].items()):
        lang = page.split("/")[0]
        if lang in queries and rule.get("query"):
            queries[lang].add(rule["query"])
        if page.startswith("ja/pokemon/") and rule.get("query"):
            yield "https://books.rakuten.co.jp/search?sitem=" + quote(rule["query"], safe="")
    for lang, terms in queries.items():
        for query in terms:
            yield f"https://www.kkday.com/{lang.lower()}/product/productlist/" + quote(query, safe="")


def same_page(requested, final):
    """末尾の / とクエリだけの違いは同じページとして扱う。"""
    source, landing = urlsplit(requested), urlsplit(final)
    return source.netloc == landing.netloc and source.path.rstrip("/") == landing.path.rstrip("/")


def check(url):
    try:
        with urlopen(Request(url, headers={"User-Agent": "PokefutaLinkReview/1.0 (+https://pokefuta.com/about)"}), timeout=12) as res:
            if not same_page(url, res.url):
                return "redirect"
            body = res.read(2000000).decode("utf-8", "replace")
    except HTTPError as exc:
        if exc.code in (404, 410):
            return "gone" if same_page(url, exc.geturl()) else "redirect"
        return f"http-{exc.code}"
    except OSError:
        return "unknown"
    text = re.sub(r"<(script|style)\b.*?</\1>", "", body, flags=re.S | re.I)
    if "現在販売を停止しております" in text:
        return "suspended"
    if not re.search(r"<title[^>]*>[^<]*(?:楽天|KKday)", text, re.I):
        return "unknown"
    return "reachable"


def propose(config, reports):
    proposal = deepcopy(config)
    for item in proposal["experiences"].values():
        url = f'https://experiences.travel.rakuten.co.jp/experiences/{item["product_id"]}'
        if len(reports) >= 2 and all(r.get(url) in ("gone", "suspended") for r in reports):
            item["enabled"] = False
    return proposal


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, help="ローカルで点検する場合の dataset")
    args = parser.parse_args()
    out = args.output
    out.mkdir(exist_ok=True, parents=True)

    def load(name):
        if args.dataset:
            return json.loads((args.dataset / name).read_text())
        return json.loads(subprocess.check_output([
            "gh", "api", f"repos/nishiokya/pokefuta-tracker/contents/dataset/{name}?ref=main",
            "-H", "Accept: application/vnd.github.raw+json"], timeout=40))

    try:
        config = load("affiliate_links.json")
    except subprocess.CalledProcessError:
        # 初回のマージ前だけ、同梱した設定を使う。main 取得後は古い設定に戻さない。
        if (out / "main-seen").exists() or not Path("seed.json").exists():
            raise
        print("Using pre-merge seed")
        config = json.loads(Path("seed.json").read_text())
    else:
        if not args.dataset:
            (out / "main-seen").touch()
    plush = load("pokemon_plush_links.json")
    today = date.today()
    yesterday = out / f"{today - timedelta(days=1)}.json"
    previous = json.loads(yesterday.read_text()) if yesterday.exists() else {}
    report = {}
    blocked = set()
    for url in sorted(set(targets(config, plush))):
        # 体験は毎日。それ以外は曜日で分散し、同じページを週1回だけ確認する。
        if urlsplit(url).hostname != "experiences.travel.rakuten.co.jp" and zlib.crc32(url.encode()) % 7 != today.weekday():
            continue
        host = urlsplit(url).hostname
        if host in blocked:
            report[url] = "skipped-blocked"
            continue
        report[url] = check(url)
        if report[url] in ("http-403", "http-429"):
            blocked.add(host)
        time.sleep(1)
    candidate = propose(config, [previous, report])
    for name, data in [(str(today), report), ("affiliate_links.proposed", candidate)]:
        tmp = out / f"{name}.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        tmp.replace(out / f"{name}.json")
    print(today, Counter(report.values()), "updated:", candidate != config)


if __name__ == "__main__":
    main()
