"""Pull Minh's own recent TFT matches and rank (account-v1, tft-match-v1, tft-league-v1)."""
import hashlib
import os
import sys

from common import CONFIG, DATA, RiotError, compact_match, read_json, riot_from_env, set_status, write_json, now_iso


def key_hint():
    return hashlib.sha256(os.environ.get("RIOT_API_KEY", "").encode()).hexdigest()[:10]


def resolve_account(riot):
    """PUUIDs are encrypted per API key, so re-resolve whenever the key changes."""
    path = DATA / "me" / "account.json"
    acc = read_json(path)
    if acc and acc.get("key_hint") == key_hint():
        return acc
    rid = CONFIG["riot_id"]
    a = riot.get(CONFIG["account_cluster"], f"/riot/account/v1/accounts/by-riot-id/{rid['game_name']}/{rid['tag_line']}")
    if not a:
        raise RiotError(404, "account", "Riot ID not found")
    acc = {"puuid": a["puuid"], "game_name": a.get("gameName"), "tag_line": a.get("tagLine"), "key_hint": key_hint()}
    write_json(path, acc, pretty=True)
    return acc


def anonymize(match, my_puuid):
    """The repo may be public: keep Minh's own name, drop other players' names and PUUIDs."""
    me_name = f"{CONFIG['riot_id']['game_name']}#{CONFIG['riot_id']['tag_line']}".lower()
    for p in match["p"]:
        mine = p.get("pu") == my_puuid or (p.get("n") or "").lower() == me_name
        p["me"] = mine
        if not mine:
            p["n"] = None
        p.pop("pu", None)
    return match


def main():
    riot = riot_from_env()
    acc = resolve_account(riot)
    puuid = acc["puuid"]

    ids = riot.get(CONFIG["match_cluster"], f"/tft/match/v1/matches/by-puuid/{puuid}/ids",
                   {"start": 0, "count": CONFIG.get("my_match_count", 60)}) or []
    mdir = DATA / "me" / "matches"
    mdir.mkdir(parents=True, exist_ok=True)
    new = 0
    for mid in ids:
        f = mdir / f"{mid}.json"
        if f.exists():
            continue
        m = riot.get(CONFIG["match_cluster"], f"/tft/match/v1/matches/{mid}")
        if m:
            write_json(f, anonymize(compact_match(m), puuid))
            new += 1

    entries = riot.get(CONFIG["platform"], f"/tft/league/v1/by-puuid/{puuid}") or []
    ranked = next((e for e in entries if e.get("queueType") == "RANKED_TFT"), None)
    hist_path = DATA / "me" / "rank_history.json"
    hist = read_json(hist_path, []) or []
    if ranked:
        snap = {"at": now_iso(), "tier": ranked.get("tier"), "rank": ranked.get("rank"),
                "lp": ranked.get("leaguePoints"), "w": ranked.get("wins"), "l": ranked.get("losses")}
        last = hist[-1] if hist else None
        if not last or any(last.get(k) != snap[k] for k in ("tier", "rank", "lp", "w", "l")):
            hist.append(snap)
            write_json(hist_path, hist[-500:], pretty=True)

    set_status("matches", ok=True, new=new, total=len(list(mdir.glob("*.json"))), calls=riot.count,
               riot_id=f"{acc.get('game_name')}#{acc.get('tag_line')}")
    print(f"matches: {new} new, rank={ranked and ranked.get('tier')}")


if __name__ == "__main__":
    try:
        main()
    except RiotError as e:
        hint = {401: "key thiếu hoặc sai", 403: "key hết hạn hoặc chưa được duyệt",
                404: "không tìm thấy Riot ID", 0: "chưa có RIOT_API_KEY trong Secrets"}.get(e.code, "")
        set_status("matches", ok=False, error=f"{e.code} {hint}".strip())
        print("matches failed:", e)
        sys.exit(0)
    except Exception as e:
        set_status("matches", ok=False, error=str(e)[:300])
        print("matches failed:", e)
        sys.exit(0)
