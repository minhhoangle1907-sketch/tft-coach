"""Sample final boards from top VN2 ladder players for the current patch (static, aggregate reference)."""
import collections
import os
import sys
import time

from common import CONFIG, DATA, RiotError, compact_match, patch_of, read_json, riot_from_env, set_status, write_json, now_iso


def due():
    state = read_json(DATA / "meta" / "state.json") or {}
    static = read_json(DATA / "static" / "set.json") or {}
    if os.environ.get("FORCE_META") == "true":
        return True
    if not state:
        return True
    if state.get("cdragon_version") != static.get("cdragon_version"):
        return True  # new patch
    age_days = (time.time() - state.get("epoch", 0)) / 86400
    return age_days >= CONFIG["meta"]["refresh_days"]


def main():
    if not due():
        print("meta: not due")
        return
    cfg = CONFIG["meta"]
    riot = riot_from_env()
    plat, cluster = CONFIG["platform"], CONFIG["match_cluster"]

    entries = []
    for tier in ("challenger", "grandmaster", "master"):
        lst = riot.get(plat, f"/tft/league/v1/{tier}", {"queue": "RANKED_TFT"}) or {}
        for e in lst.get("entries", []):
            if e.get("puuid"):
                entries.append((e.get("leaguePoints", 0), e["puuid"]))
        if len(entries) >= cfg["top_players"]:
            break
    entries.sort(reverse=True)
    puuids = [p for _, p in entries[: cfg["top_players"]]]

    since = int(time.time() - cfg["lookback_days"] * 86400)
    ids = []
    seen = set()
    for pu in puuids:
        got = riot.get(cluster, f"/tft/match/v1/matches/by-puuid/{pu}/ids",
                       {"start": 0, "count": cfg["matches_per_player"], "startTime": since}) or []
        for mid in got:
            if mid not in seen:
                seen.add(mid)
                ids.append(mid)
        if len(ids) >= cfg["max_matches"] * 1.4:
            break

    matches = []
    ranked = set(CONFIG.get("ranked_queue_ids", [1100]))
    for mid in ids:
        if len(matches) >= cfg["max_matches"]:
            break
        m = riot.get(cluster, f"/tft/match/v1/matches/{mid}")
        if not m:
            continue
        c = compact_match(m)
        for p in c["p"]:  # meta sample stays anonymous
            p.pop("pu", None)
            p["n"] = None
        if c["q"] in ranked:
            matches.append(c)

    patches = collections.Counter(patch_of(m["ver"]) for m in matches)
    latest = max((p for p in patches if p), key=lambda p: tuple(int(x) for x in p.split(".")), default=None)
    keep = [m for m in matches if patch_of(m["ver"]) == latest]
    if len(keep) < 80:  # early in a patch: fall back to everything sampled
        keep = matches
    boards = []
    for m in keep:
        for p in m["p"]:
            boards.append({"pl": p["pl"], "lv": p["lv"], "tr": p["tr"], "u": p["u"], "aug": p["aug"], "m": m["id"]})

    static = read_json(DATA / "static" / "set.json") or {}
    write_json(DATA / "meta" / "boards.json", {"patch": latest, "matches": len(keep), "boards": boards})
    write_json(DATA / "meta" / "state.json", {"at": now_iso(), "epoch": time.time(), "patch": latest,
                                              "cdragon_version": static.get("cdragon_version"),
                                              "players": len(puuids), "matches": len(keep)}, pretty=True)
    set_status("meta", ok=True, patch=latest, matches=len(keep), players=len(puuids), calls=riot.count)
    print(f"meta: patch {latest}, {len(keep)} matches from {len(puuids)} players, {riot.count} calls")


if __name__ == "__main__":
    try:
        main()
    except RiotError as e:
        set_status("meta", ok=False, error=f"{e.code}")
        print("meta failed:", e)
        sys.exit(0)
    except Exception as e:
        set_status("meta", ok=False, error=str(e)[:300])
        print("meta failed:", e)
        sys.exit(0)
