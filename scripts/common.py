"""Shared helpers: paths, JSON IO, status log, rate-limited Riot API client."""
import collections
import datetime as dt
import json
import os
import pathlib
import time

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
CDRAGON = "https://raw.communitydragon.org/latest"


def now_iso():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_json(path, obj, pretty=False):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        if pretty:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        else:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    tmp.replace(path)


def read_json(path, default=None):
    path = pathlib.Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def set_status(section, **fields):
    """Record the outcome of each step in data/status.json (read by the page and by Claude)."""
    path = DATA / "status.json"
    status = read_json(path, {}) or {}
    entry = status.get(section, {})
    entry.update(fields)
    entry["at"] = now_iso()
    status[section] = entry
    write_json(path, status, pretty=True)


class RiotError(Exception):
    def __init__(self, code, url, body=""):
        super().__init__(f"{code} {url} {body[:200]}")
        self.code = code


class Riot:
    """Riot API client that stays under personal-key limits (20/1s, 100/2min per routing value)."""

    SHORT = (18, 1.0)
    LONG = (95, 120.0)

    def __init__(self, key):
        if not key:
            raise RiotError(0, "", "RIOT_API_KEY missing")
        self.s = requests.Session()
        self.s.headers.update({"X-Riot-Token": key, "User-Agent": "minh-tft-coach/1.0"})
        self.hist = collections.defaultdict(collections.deque)
        self.count = 0

    def _wait(self, host):
        q = self.hist[host]
        while True:
            now = time.time()
            while q and now - q[0] > self.LONG[1]:
                q.popleft()
            recent = sum(1 for t in q if now - t < self.SHORT[1])
            if len(q) >= self.LONG[0]:
                time.sleep(self.LONG[1] - (now - q[0]) + 0.3)
                continue
            if recent >= self.SHORT[0]:
                time.sleep(self.SHORT[1])
                continue
            q.append(now)
            return

    def get(self, host, path, params=None):
        url = f"https://{host}.api.riotgames.com{path}"
        for attempt in range(6):
            self._wait(host)
            r = self.s.get(url, params=params, timeout=30)
            self.count += 1
            if r.status_code == 429:
                time.sleep(int(r.headers.get("Retry-After", "10")) + 1)
                continue
            if r.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 404:
                return None
            if r.status_code != 200:
                raise RiotError(r.status_code, url, r.text)
            return r.json()
        raise RiotError(-1, url, "retries exhausted")


def riot_from_env():
    return Riot(os.environ.get("RIOT_API_KEY", "").strip())


def compact_match(m):
    """Keep only what the coach needs from a TFT match (final boards of all 8 players)."""
    info, meta = m["info"], m["metadata"]
    players = []
    for p in info.get("participants", []):
        players.append({
            "n": f'{p.get("riotIdGameName", "?")}#{p.get("riotIdTagline", "")}',
            "pu": p.get("puuid"),
            "pl": p.get("placement"),
            "lv": p.get("level"),
            "g": p.get("gold_left"),
            "lr": p.get("last_round"),
            "te": round(p.get("time_eliminated", 0) or 0),
            "dmg": p.get("total_damage_to_players"),
            "aug": p.get("augments", []) or [],
            "tr": [[t.get("name"), t.get("num_units"), t.get("style"), t.get("tier_current"), t.get("tier_total")]
                   for t in p.get("traits", []) if (t.get("tier_current") or 0) > 0],
            "u": [[u.get("character_id"), u.get("tier"), u.get("itemNames", []) or []] for u in p.get("units", [])],
        })
    return {
        "id": meta.get("match_id"),
        "t": info.get("game_datetime"),
        "len": round(info.get("game_length", 0) or 0),
        "q": info.get("queue_id"),
        "set": info.get("tft_set_number"),
        "type": info.get("tft_game_type"),
        "ver": info.get("game_version"),
        "p": players,
    }


def patch_of(version):
    """'Version 16.24.712.9001 (Dec ...)' -> '16.24'"""
    if not version:
        return None
    for tok in version.replace("Version", " ").split():
        parts = tok.split(".")
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            return f"{parts[0]}.{parts[1]}"
    return None
