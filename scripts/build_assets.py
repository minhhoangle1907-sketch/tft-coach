"""Download and shrink the icons the page needs (champions, traits, items, my augments) to data/icons/."""
import io

import requests
from PIL import Image

from common import DATA, read_json

SIZE = {"c": 64, "t": 40, "i": 48, "a": 48}


def fetch(url, dest, size):
    if dest.exists():
        return False
    try:
        r = requests.get(url, timeout=60)
        if r.status_code != 200:
            return False
        im = Image.open(io.BytesIO(r.content)).convert("RGBA")
        im.thumbnail((size, size), Image.LANCZOS)
        dest.parent.mkdir(parents=True, exist_ok=True)
        im.save(dest, "WEBP", quality=82, method=4)
        return True
    except Exception as e:
        print("icon failed", url, e)
        return False


def main():
    static = read_json(DATA / "static" / "set.json")
    site = read_json(DATA / "derived" / "site.json")
    if not static or not site:
        print("assets: nothing to do")
        return
    out = DATA / "icons"
    got = 0
    champ = {c["id"]: c for c in static["champions"]}
    trait = {t["id"]: t for t in static["traits"]}
    items = {i["id"]: i for i in static["items"]}
    for cid in site["champions"]:
        if champ.get(cid, {}).get("icon"):
            got += fetch(champ[cid]["icon"], out / "c" / f"{cid}.webp", SIZE["c"])
    for tid in site["traits"]:
        if trait.get(tid, {}).get("icon"):
            got += fetch(trait[tid]["icon"], out / "t" / f"{tid}.webp", SIZE["t"])
    for iid in site["items"]:
        if items.get(iid, {}).get("icon"):
            got += fetch(items[iid]["icon"], out / "i" / f"{iid}.webp", SIZE["i"])
    for aid in site.get("augments", {}):
        a = static.get("augments", {}).get(aid) or {}
        if a.get("icon"):
            got += fetch(a["icon"], out / "a" / f"{aid}.webp", SIZE["a"])
    print(f"assets: {got} new icons")


if __name__ == "__main__":
    main()
