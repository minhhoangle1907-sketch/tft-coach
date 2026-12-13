"""Turn raw data into everything the coach page shows: comp library, item tables, pivots, my games.

Everything here is static or post-game: nothing reads a live game.
Output: data/derived/site.json
"""
import collections
import glob
import statistics

from common import CONFIG, DATA, patch_of, read_json, write_json, now_iso

ROWS, COLS = 4, 7  # row 0 = front line, row 3 = back line


def load():
    static = read_json(DATA / "static" / "set.json") or {}
    meta = read_json(DATA / "meta" / "boards.json") or {"boards": []}
    mine = [read_json(f) for f in glob.glob(str(DATA / "me" / "matches" / "*.json"))]
    mine = sorted([m for m in mine if m], key=lambda m: m.get("t") or 0, reverse=True)
    reviews = {}
    for f in glob.glob(str(DATA / "reviews" / "*.json")):
        r = read_json(f)
        if r and r.get("id"):
            reviews[r["id"]] = r
    return static, meta, mine, reviews


class Ctx:
    def __init__(self, static):
        self.n = static.get("set")
        self.prefix = (static.get("prefix") or f"TFT{self.n}") + "_"
        self.champ = {c["id"]: c for c in static.get("champions", [])}
        self.trait = {t["id"]: t for t in static.get("traits", [])}
        self.items = {i["id"]: i for i in static.get("items", [])}
        self.aug = static.get("augments", {})
        self.components = static.get("components", [])
        comp_set = set(self.components)
        self.completed = {i for i, it in self.items.items()
                          if len(it.get("comp") or []) == 2 and all(c in comp_set for c in it["comp"])}

    def cost(self, unit):
        return (self.champ.get(unit) or {}).get("cost", 0)

    def vi(self, kind, key):
        src = {"c": self.champ, "t": self.trait, "i": self.items}[kind]
        obj = src.get(key)
        if obj:
            return obj.get("vi") or obj.get("en") or key
        return key.split("_", 1)[-1] if key else key

    def aug_vi(self, key):
        a = self.aug.get(key) or {}
        return a.get("vi") or a.get("en") or (key.split("_Augment_", 1)[-1] if key else key)


def real_units(ctx, units):
    return [u for u in units if u[0] in ctx.champ]


def carry_of(ctx, units):
    us = real_units(ctx, units)
    if not us:
        return None
    best = max(us, key=lambda u: (sum(1 for i in u[2] if i in ctx.completed), ctx.cost(u[0]), u[1] or 0))
    return best[0] if sum(1 for i in best[2] if i in ctx.completed) >= 2 else None


def main_trait(traits):
    cand = [t for t in traits if (t[4] or 0) > 1 and (t[3] or 0) > 0]
    if not cand:
        return None
    return max(cand, key=lambda t: (t[1] or 0, t[3] or 0))[0]


def signature(ctx, board):
    return main_trait(board["tr"]), carry_of(ctx, board["u"])


def unit_set(ctx, units):
    return {u[0] for u in real_units(ctx, units)}


def jacc(a, b):
    return len(a & b) / len(a | b) if (a or b) else 0.0


def position(ctx, units, carry):
    """Rule-based starting layout: tanks front-centre, ranged carry in a back corner."""
    taken = set()
    out = []

    def place(u, prefs):
        for r, c in prefs:
            if (r, c) not in taken:
                taken.add((r, c))
                out.append([u, r, c])
                return

    def rng(u):
        return (ctx.champ.get(u) or {}).get("range") or 1

    def hp(u):
        return (ctx.champ.get(u) or {}).get("hp") or 0

    centre = [3, 2, 4, 1, 5, 0, 6]
    order = sorted(units, key=lambda u: (u != carry, -hp(u)))
    for u in order:
        r = rng(u)
        if u == carry:
            if r >= 4:
                place(u, [(3, 0), (3, 6)])
            else:
                place(u, [(1, 3), (1, 2), (0, 3)])
        elif r <= 1:
            place(u, [(0, c) for c in centre] + [(1, c) for c in centre])
        elif r <= 3:
            place(u, [(2, c) for c in [1, 2, 5, 4, 3, 0, 6]] + [(1, c) for c in centre])
        else:
            place(u, [(3, c) for c in [1, 2, 6, 5, 4, 3, 0]] + [(2, c) for c in centre])
    return out


def build_comps(ctx, boards):
    total = len(boards) or 1
    groups = collections.defaultdict(list)
    for b in boards:
        t, c = signature(ctx, b)
        if t and c:
            groups[(t, c)].append(b)
    min_n = CONFIG["meta"]["min_group_size"]
    comps = []
    for (t, c), bs in groups.items():
        if len(bs) < min_n:
            continue
        pls = [b["pl"] for b in bs]
        presence = collections.Counter()
        carry_items = collections.Counter()
        stars = []
        second = collections.Counter()
        second_items = collections.defaultdict(collections.Counter)
        levels = []
        for b in bs:
            levels.append(b["lv"] or 0)
            us = real_units(ctx, b["u"])
            for u in {x[0] for x in us}:
                presence[u] += 1
            for u in us:
                if u[0] == c:
                    stars.append(u[1] or 1)
                    for i in set(u[2]):
                        if i in ctx.completed or i in ctx.items:
                            carry_items[i] += 1
            others = [u for u in us if u[0] != c and u[2]]
            if others:
                s = max(others, key=lambda u: (len(u[2]), ctx.cost(u[0])))
                second[s[0]] += 1
                for i in set(s[2]):
                    second_items[s[0]][i] += 1
        n = len(bs)
        core = sorted([u for u, k in presence.items() if k / n >= 0.6], key=lambda u: (ctx.cost(u), u))
        flex = sorted([u for u, k in presence.items() if 0.3 <= k / n < 0.6], key=lambda u: -presence[u])[:4]
        bis = [i for i, _ in carry_items.most_common(6)]
        sec = second.most_common(1)[0][0] if second else None
        lvl = statistics.median(levels) if levels else 8
        star = statistics.median(stars) if stars else 2
        style = "Reroll" if ctx.cost(c) <= 3 and star >= 3 else "Lên cấp"
        board_units = (core + flex)[: max(int(lvl), len(core))]
        if c not in board_units:
            board_units.append(c)
        comps.append({
            "id": f"{t}|{c}",
            "name": f"{ctx.vi('t', t)} · {ctx.vi('c', c)}",
            "trait": t, "carry": c, "n": n,
            "freq": round(n / total * 100, 1),
            "avg": round(sum(pls) / n, 2),
            "top4": round(sum(1 for p in pls if p <= 4) / n * 100, 1),
            "first": round(sum(1 for p in pls if p == 1) / n * 100, 1),
            "core": core, "flex": flex,
            "carry_star": star, "level": lvl, "style": style,
            "bis": bis[:3], "alt_items": bis[3:6],
            "second": sec, "second_items": [i for i, _ in second_items[sec].most_common(3)] if sec else [],
            "layout": position(ctx, board_units, c),
        })
    comps.sort(key=lambda x: (x["avg"], -x["n"]))
    return comps


def components_of(ctx, items):
    out = collections.Counter()
    for i in items:
        for c in (ctx.items.get(i) or {}).get("comp") or []:
            out[c] += 1
    return out


def add_pivots(ctx, comps):
    for a in comps:
        ca = components_of(ctx, a["bis"])
        ua = set(a["core"])
        scored = []
        for b in comps:
            if b is a or b["carry"] == a["carry"]:
                continue
            cb = components_of(ctx, b["bis"])
            inter = sum((ca & cb).values())
            union = sum((ca | cb).values()) or 1
            item_sim = inter / union
            unit_sim = jacc(ua, set(b["core"]))
            scored.append((round(item_sim * 0.7 + unit_sim * 0.3, 3), b["id"], round(item_sim, 2)))
        scored.sort(reverse=True)
        a["pivots"] = [{"id": i, "score": s, "item_overlap": io} for s, i, io in scored[:3]]


def component_table(ctx, comps):
    """Static lookup: for each component, which meta comps use it on their carry's items."""
    table = {}
    for comp in ctx.components:
        rows = []
        for c in comps:
            k = components_of(ctx, c["bis"]).get(comp, 0)
            if k:
                rows.append((k, -c["avg"], c["id"]))
        rows.sort(reverse=True)
        table[comp] = [{"id": i, "uses": k} for k, _, i in rows[:6]]
    return table


def recipes(ctx, freq):
    comps = [c for c in ctx.components if any(c in (ctx.items[i]["comp"] or []) for i in ctx.completed)]
    out = []
    for x in range(len(comps)):
        for y in range(x, len(comps)):
            a, b = comps[x], comps[y]
            cands = [i for i in ctx.completed if sorted(ctx.items[i]["comp"]) == sorted([a, b])]
            if not cands:
                continue
            best = max(cands, key=lambda i: (freq.get(i, 0), i.startswith(ctx.prefix), i.startswith("TFT_Item_")))
            out.append([a, b, best])
    return comps, out


def item_holders(ctx, boards):
    hold = collections.defaultdict(collections.Counter)
    for b in boards:
        if b["pl"] > 4:
            continue
        for u in real_units(ctx, b["u"]):
            for i in set(u[2]):
                if i in ctx.completed:
                    hold[i][u[0]] += 1
    return {i: [[u, k] for u, k in c.most_common(5)] for i, c in hold.items()}


def stage(r):
    if not r:
        return "?"
    return f"1-{r}" if r <= 4 else f"{2 + (r - 5) // 7}-{(r - 5) % 7 + 1}"


def nearest_comp(ctx, comps, board):
    t, c = signature(ctx, board)
    us = unit_set(ctx, board["u"])
    best, score = None, 0.0
    for comp in comps:
        s = jacc(us, set(comp["core"])) + (0.5 if comp["carry"] == c else 0) + (0.2 if comp["trait"] == t else 0)
        if s > score:
            best, score = comp, s
    return (best["id"] if best and score >= 0.7 else None), t, c


def build_me(ctx, comps, mine, reviews):
    rid = CONFIG["riot_id"]
    me_name = f"{rid['game_name']}#{rid['tag_line']}".lower()
    acc = read_json(DATA / "me" / "account.json") or {}
    comp_by_id = {c["id"]: c for c in comps}
    games = []
    for m in mine:
        me = next((p for p in m["p"] if p.get("me") or (p.get("n") or "").lower() == me_name or
                   (acc.get("puuid") and p.get("pu") == acc.get("puuid"))), None)
        if not me:
            continue
        cid, t, c = nearest_comp(ctx, comps, me)
        my_units = unit_set(ctx, me["u"])
        contested = []
        for p in m["p"]:
            if p is me:
                continue
            pt, pc = signature(ctx, p)
            ov = jacc(my_units, unit_set(ctx, p["u"]))
            if (c and pc == c) or ov >= 0.5:
                contested.append({"n": (p.get("n") or f"Đối thủ hạng {p['pl']}").split("#")[0], "pl": p["pl"],
                                  "carry": pc, "overlap": round(ov, 2)})
        flags = []
        carry_items = next((u[2] for u in me["u"] if u[0] == c), []) if c else []
        if me["pl"] >= 5 and (me.get("g") or 0) >= 30:
            flags.append(f"Bị loại khi còn {me['g']} vàng")
        if me["pl"] >= 5 and (me.get("lv") or 0) <= 7 and (me.get("lr") or 0) >= 26:
            flags.append(f"Mới cấp {me['lv']} lúc bị loại ở vòng {stage(me.get('lr'))}")
        if c is None:
            flags.append("Không có carry nào đủ 2 món hoàn chỉnh")
        if len(contested) >= 2:
            flags.append(f"Bị {len(contested)} người tranh bài")
        if cid and carry_items:
            bis = set(comp_by_id[cid]["bis"] + comp_by_id[cid]["alt_items"])
            off = [i for i in carry_items if i in ctx.completed and i not in bis]
            if off:
                flags.append("Đồ carry lệch so với meta: " + ", ".join(ctx.vi("i", i) for i in off))
        games.append({
            "id": m["id"], "t": m["t"], "len": m["len"], "q": m["q"],
            "ranked": m["q"] in set(CONFIG.get("ranked_queue_ids", [1100])),
            "patch": patch_of(m.get("ver")),
            "pl": me["pl"], "lv": me["lv"], "g": me.get("g"), "stage": stage(me.get("lr")), "dmg": me.get("dmg"),
            "aug": me.get("aug", []), "tr": me["tr"], "u": real_units(ctx, me["u"]),
            "comp": cid, "trait": t, "carry": c,
            "contested": sorted(contested, key=lambda x: x["pl"]),
            "flags": flags,
            "review": reviews.get(m["id"]),
        })

    ranked = [g for g in games if g["ranked"]]
    recent = ranked[:20]
    by_comp = collections.defaultdict(list)
    for g in ranked:
        by_comp[g["comp"] or f"other|{g['carry'] or '?'}"].append(g["pl"])
    summary = {
        "games": len(games), "ranked": len(ranked),
        "avg20": round(sum(g["pl"] for g in recent) / len(recent), 2) if recent else None,
        "top4_20": round(sum(1 for g in recent if g["pl"] <= 4) / len(recent) * 100) if recent else None,
        "firsts": sum(1 for g in ranked if g["pl"] == 1),
        "by_comp": sorted([{"id": k, "n": len(v), "avg": round(sum(v) / len(v), 2)} for k, v in by_comp.items()],
                          key=lambda x: -x["n"]),
        "contested_rate": round(sum(1 for g in recent if len(g["contested"]) >= 2) / len(recent) * 100) if recent else None,
    }
    return {"summary": summary, "games": games, "rank": read_json(DATA / "me" / "rank_history.json", []) or []}


def practice(ctx, comps, me):
    """Scenarios from Minh's own lost games, answered with the static pivot table."""
    comp_by_id = {c["id"]: c for c in comps}
    out = []
    for g in me["games"]:
        if g["pl"] < 5 or not g["comp"] or len(g["contested"]) < 1:
            continue
        piv = comp_by_id[g["comp"]].get("pivots") or []
        if not piv:
            continue
        out.append({"game": g["id"], "comp": g["comp"], "contested": len(g["contested"]),
                    "answer": piv[0]["id"], "options": [p["id"] for p in piv]})
    return out[:30]


def main():
    static, meta, mine, reviews = load()
    if not static:
        print("no static data yet")
        return
    ctx = Ctx(static)
    boards = meta.get("boards", [])
    comps = build_comps(ctx, boards)
    add_pivots(ctx, comps)
    freq = collections.Counter(i for b in boards for u in b["u"] for i in u[2])
    for m in mine:
        for p in m["p"]:
            for u in p["u"]:
                freq.update(u[2])
    comp_list, recipe_rows = recipes(ctx, freq)
    holders = item_holders(ctx, boards)
    me = build_me(ctx, comps, mine, reviews)

    used_items = set(ctx.components) | {r[2] for r in recipe_rows}
    for c in comps:
        used_items.update(c["bis"] + c["alt_items"] + c["second_items"])
    for g in me["games"]:
        for u in g["u"]:
            used_items.update(u[2])
    used_items = {i for i in used_items if i in ctx.items}
    augs = {a for g in me["games"] for a in g["aug"]}

    site = {
        "generated_at": now_iso(),
        "set": static.get("set"), "set_name": static.get("set_name"),
        "cdragon_version": static.get("cdragon_version"),
        "patch": meta.get("patch"), "meta_matches": meta.get("matches", 0), "meta_boards": len(boards),
        "riot_id": f"{CONFIG['riot_id']['game_name']}#{CONFIG['riot_id']['tag_line']}",
        "status": read_json(DATA / "status.json", {}),
        "champions": {k: {"vi": v["vi"], "en": v["en"], "cost": v["cost"], "traits": v["traits"],
                          "range": v.get("range"), "ability": v.get("ability", {}).get("name")}
                      for k, v in ctx.champ.items()},
        "traits": {k: {"vi": v["vi"], "fx": v["fx"], "desc": v["desc"][:400]} for k, v in ctx.trait.items()},
        "items": {k: {"vi": ctx.items[k]["vi"], "comp": ctx.items[k]["comp"], "desc": ctx.items[k]["desc"][:300]}
                  for k in sorted(used_items)},
        "augments": {a: ctx.aug_vi(a) for a in augs},
        "components": comp_list,
        "recipes": recipe_rows,
        "comps": comps,
        "component_table": component_table(ctx, comps),
        "item_holders": holders,
        "me": me,
        "practice": practice(ctx, comps, me),
    }
    write_json(DATA / "derived" / "site.json", site)
    print(f"derived: {len(comps)} comps, {len(me['games'])} of my games, {len(recipe_rows)} recipes")


if __name__ == "__main__":
    main()
