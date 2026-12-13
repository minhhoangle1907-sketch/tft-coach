"""Download the current TFT set data (champions, traits, items, augments) from CommunityDragon.

Writes data/static/set.json. Vietnamese names come from vi_vn.json when it exists; English is the fallback.
"""
import re
import sys

import requests

from common import CDRAGON, DATA, read_json, set_status, write_json, now_iso

COMPONENTS = [
    "TFT_Item_BFSword", "TFT_Item_RecurveBow", "TFT_Item_NeedlesslyLargeRod", "TFT_Item_TearOfTheGoddess",
    "TFT_Item_ChainVest", "TFT_Item_NegatronCloak", "TFT_Item_GiantsBelt", "TFT_Item_SparringGloves",
    "TFT_Item_Spatula", "TFT_Item_FryingPan",
]


def get_json(url, required=True):
    r = requests.get(url, timeout=180)
    if r.status_code != 200:
        if required:
            raise RuntimeError(f"{r.status_code} {url}")
        return None
    return r.json()


def asset(path):
    if not path:
        return None
    p = path.lower()
    p = re.sub(r"\.(tex|dds)$", ".png", p)
    return f"{CDRAGON}/game/{p}"


TAG = re.compile(r"<[^>]+>")
VAR = re.compile(r"@([A-Za-z0-9_.:]+?)(\*100)?@")


def clean(desc, effects=None):
    if not desc:
        return ""
    s = desc.replace("<br>", "\n").replace("<br/>", "\n")
    s = TAG.sub("", s)
    s = re.sub(r"%i:[^%]+%", "", s)
    eff = {k.lower(): v for k, v in (effects or {}).items()}

    def sub(m):
        v = eff.get(m.group(1).lower())
        if not isinstance(v, (int, float)):
            return "?"
        if m.group(2):
            v = v * 100
        return str(round(v)) if abs(v - round(v)) < 0.05 else f"{v:.1f}"

    s = VAR.sub(sub, s)
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


def current_set(data):
    best = None
    for sd in data.get("setData", []) or []:
        m = re.fullmatch(r"TFTSet(\d+)", sd.get("mutator", "") or "")
        if m and sd.get("champions"):
            n = int(m.group(1))
            if best is None or n > best[0]:
                best = (n, sd)
    if best:
        return best
    sets = data.get("sets") or {}
    nums = [int(k) for k, v in sets.items() if str(k).isdigit() and v.get("champions")]
    if not nums:
        raise RuntimeError("no TFT set found in CommunityDragon data")
    n = max(nums)
    return n, sets[str(n)]


def main():
    meta = get_json(f"{CDRAGON}/content-metadata.json", required=False) or {}
    version = meta.get("version") or "unknown"
    old = read_json(DATA / "static" / "set.json")
    force = "--force" in sys.argv
    if old and old.get("cdragon_version") == version and version != "unknown" and not force:
        set_status("static", ok=True, changed=False, version=version, set=old.get("set"))
        print("static data unchanged", version)
        return

    en = get_json(f"{CDRAGON}/cdragon/tft/en_us.json")
    vi = get_json(f"{CDRAGON}/cdragon/tft/vi_vn.json", required=False)
    n, sd_en = current_set(en)
    sd_vi = None
    if vi:
        for sd in vi.get("setData", []) or []:
            if sd.get("mutator") == sd_en.get("mutator"):
                sd_vi = sd
        if sd_vi is None and (vi.get("sets") or {}).get(str(n)):
            sd_vi = vi["sets"][str(n)]

    vi_champ = {c["apiName"]: c for c in (sd_vi or {}).get("champions", []) if c.get("apiName")}
    vi_trait = {t["apiName"]: t for t in (sd_vi or {}).get("traits", []) if t.get("apiName")}
    vi_items = {i["apiName"]: i for i in (vi or {}).get("items", []) if i.get("apiName")}

    trait_by_name = {}
    traits = []
    for t in sd_en.get("traits", []):
        api = t.get("apiName")
        if not api:
            continue
        tv = vi_trait.get(api, {})
        trait_by_name[t.get("name")] = api
        traits.append({
            "id": api,
            "en": t.get("name"),
            "vi": tv.get("name") or t.get("name"),
            "desc": clean(tv.get("desc") or t.get("desc")),
            "fx": [[e.get("minUnits"), e.get("maxUnits"), e.get("style")] for e in t.get("effects", [])],
            "icon": asset(t.get("icon")),
        })

    champions = []
    prefix = f"TFT{n}_"
    for c in sd_en.get("champions", []):
        api = c.get("apiName") or ""
        cost = c.get("cost") or 0
        if not api.startswith(prefix) or not c.get("traits") or not (1 <= cost <= 7):
            continue
        cv = vi_champ.get(api, {})
        st = c.get("stats") or {}
        ab = cv.get("ability") or c.get("ability") or {}
        champions.append({
            "id": api,
            "en": c.get("name"),
            "vi": cv.get("name") or c.get("name"),
            "cost": cost,
            "traits": [trait_by_name.get(x, x) for x in c.get("traits", [])],
            "role": c.get("role"),
            "range": st.get("range"),
            "hp": st.get("hp"),
            "ad": st.get("damage"),
            "armor": st.get("armor"),
            "mr": st.get("magicResist"),
            "mana": [st.get("initialMana"), st.get("mana")],
            "ability": {"name": ab.get("name"), "desc": clean(ab.get("desc"))[:600]},
            "icon": asset(c.get("squareIcon") or c.get("tileIcon") or c.get("icon")),
        })

    items, augments = [], {}
    for it in en.get("items", []):
        api = it.get("apiName") or ""
        iv = vi_items.get(api, {})
        name_vi = iv.get("name") or it.get("name")
        if "Augment" in api:
            if api.startswith(prefix) or api.startswith("TFT_Augment"):
                augments[api] = {"vi": name_vi, "en": it.get("name"), "icon": asset(it.get("icon"))}
            continue
        if "_Item_" not in api:
            continue
        rich = api.startswith("TFT_Item_") or api.startswith(prefix)
        items.append({
            "id": api,
            "en": it.get("name"),
            "vi": name_vi,
            "comp": it.get("composition") or [],
            "unique": bool(it.get("unique")),
            "desc": clean(iv.get("desc") or it.get("desc"), it.get("effects")) if rich else "",
            "icon": asset(it.get("icon")),
        })

    out = {
        "cdragon_version": version,
        "set": n,
        "set_name": (sd_vi or {}).get("name") or sd_en.get("name"),
        "mutator": sd_en.get("mutator"),
        "has_vi": bool(sd_vi),
        "fetched_at": now_iso(),
        "components": COMPONENTS,
        "champions": sorted(champions, key=lambda c: (c["cost"], c["vi"])),
        "traits": sorted(traits, key=lambda t: t["vi"]),
        "items": items,
        "augments": augments,
    }
    write_json(DATA / "static" / "set.json", out)
    set_status("static", ok=True, changed=True, version=version, set=n,
               champions=len(champions), traits=len(traits), has_vi=bool(sd_vi))
    print(f"set {n}: {len(champions)} champions, {len(traits)} traits, {len(items)} items, vi={bool(sd_vi)}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # keep the workflow going; record the failure
        set_status("static", ok=False, error=str(e)[:300])
        print("static failed:", e)
        sys.exit(0)
