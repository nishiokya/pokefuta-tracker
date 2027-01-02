"""掲載枠ごとの既定値に、言語とページのパスで指定した設定を重ねる。"""
import json
import re
from pathlib import Path

CONFIG = json.loads((Path(__file__).resolve().parents[2] / "dataset/affiliate_links.json").read_text(encoding="utf8"))


def settings(page: str) -> dict:
    group = "/".join(page.split("/")[:2])
    policy = CONFIG["defaults"][group] | CONFIG["pages"].get(page, {})
    for key in ("experiment", "variant"):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", policy[key]):
            raise ValueError(f"{page} invalid {key}")
    links = policy.get("links", [])
    if len(links) != len(set(links)) or set(links) - {"hotel", "car", "experience"}:
        raise ValueError(f"{page} invalid links")
    if "experience" in links and links[-1] != "experience":
        raise ValueError(f"{page} experience must follow travel buttons")
    return policy


def attributes(policy: dict, surface: str, destination: str) -> str:
    if policy["experiment"] == "baseline":
        return ""
    return (f' data-affiliate="{destination}" data-affiliate-surface="{surface}"'
            f' data-affiliate-experiment="{policy["experiment"]}" data-affiliate-variant="{policy["variant"]}"')
