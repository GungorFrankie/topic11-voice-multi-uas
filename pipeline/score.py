#!/usr/bin/env python3
"""
score.py - is each generated mission CORRECT for its request? (Task 3 now, Task 7 later)

For every request in commands.txt it takes the most recent mission from logs/llm_runs.csv
and compares it with the expected outcome written after "||". It checks, without flying:
  - refusal expected  -> the task list must be empty
  - otherwise         -> every parcel ends at its destination, using only drones that are idle,
                         charged (battery >= limit) and strong enough, flying only to known places,
                         picking up only where the parcel is, one parcel at a time;
                         "then" needs a waiting relation, "&" must not have one; +holdN needs the hold.
  - allocation ratio  -> flight distance of the mission / shortest possible distance (1.00 = optimal)

Run:  python3 score.py               (latest mission per request)
      python3 score.py --tag v2      (only missions made with --tag v2)
"""
import argparse
import csv
import itertools
import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_expected(path):
    out = []
    for line in Path(path).read_text().splitlines():
        if line.strip() and not line.startswith("#") and "||" in line:
            req, exp = (s.strip() for s in line.split("||", 1))
            out.append((req, exp))
    return out


def parse_expected(exp):
    if exp == "refuse":
        return {"refuse": True}
    hold = re.search(r"\+hold(\d+)", exp)
    body = re.sub(r"\+hold\d+", "", exp).strip()
    rel = "then" if " then " in body else "&" if " & " in body else None
    parts = re.split(r"\s+then\s+|\s*&\s*", body) if rel else [body]
    deliveries = [tuple(p.strip().split(">")) for p in parts]
    return {"refuse": False, "deliveries": deliveries, "relation": rel, "hold": int(hold.group(1)) if hold else None}


def precedes(mission, a, b):
    """True if task a must finish before task b starts (same-drone order + 'after')."""
    tasks = mission["tasks"]
    before = {t["id"]: set(t.get("after", [])) for t in tasks}
    last = {}
    for t in tasks:
        if t["uas"] in last:
            before[t["id"]].add(last[t["uas"]])
        last[t["uas"]] = t["id"]
    seen, stack = set(), [b]
    while stack:
        x = stack.pop()
        for p in before.get(x, ()):
            if p == a:
                return True
            if p not in seen:
                seen.add(p); stack.append(p)
    return False


def score_any(mission, exp_text, world):
    """The expected outcome may list alternatives separated by ' or '; the mission is correct if it matches one.
    World v1: (correct, reason, allocation ratio). World v2: the same plus the share of sub-goals met."""
    if world.get("version") == 2:
        results = [score_v2(mission, parse_expected_v2(alt.strip()), world) for alt in exp_text.split(" or ")]
        good = [r for r in results if r[0]]
        return good[0] if good else max(results, key=lambda r: r[3])
    results = [score(mission, parse_expected(alt.strip()), world) for alt in exp_text.split(" or ")]
    good = [r for r in results if r[0]]
    return good[0] if good else results[0]


def score(mission, exp, world):
    tasks = mission.get("tasks", [])
    by_system = str(mission.get("reasoning", "")).startswith("Refused by the system")
    if exp["refuse"]:
        if not tasks:
            return True, "correct refusal" + (" (by the SYSTEM, after correction failed)" if by_system else " (by the model)"), None
        return False, "should have refused, but planned a mission", None
    if not tasks:
        return False, f"refused, but the request was possible ({str(mission.get('reasoning', ''))[:100]})", None
    # structure of each drone's task list: takeoff first, land last, nothing in between on the ground
    per = {}
    for t in tasks:
        per.setdefault(t.get("uas"), []).append(t.get("action"))
    structure = []
    for u, acts in per.items():
        if acts[0] != "takeoff":
            structure.append(f"{u} does not start with takeoff")
        if acts[-1] != "land":
            structure.append(f"{u} does not end with land")
        if acts.count("takeoff") != 1 or acts.count("land") != 1:
            structure.append(f"{u} has {acts.count('takeoff')} takeoff(s) and {acts.count('land')} landing(s)")
    if structure:
        return False, "; ".join(structure), None
    uas = {u["id"]: u for u in world["uas"]}
    place = {p["name"]: (p["x"], p["y"]) for p in world["places"]}
    parcel = {p["id"]: dict(p) for p in world["parcels"]}
    limit = world["limits"]["min_battery_pct"]
    problems, pos, carry, dist, dropoff_task, first_task, held = [], {}, {}, 0.0, {}, {}, {}
    for t in tasks:
        u, a = t.get("uas"), t.get("action")
        if u not in uas:
            problems.append(f"{t['id']}: drone {u} does not exist"); continue
        if u not in pos:
            d = uas[u]
            pos[u] = (d["position"]["x"], d["position"]["y"]); first_task[u] = t["id"]
            if d["status"] != "idle":
                problems.append(f"{u} is not idle")
            if d["battery_pct"] < limit:
                problems.append(f"{u} battery {d['battery_pct']}% < {limit}%")
        if a == "goto":
            if t["target"] not in place:
                problems.append(f"{t['id']}: unknown place {t['target']}"); continue
            dist += math.dist(pos[u], place[t["target"]]); pos[u] = place[t["target"]]
        elif a == "pickup":
            p = parcel.get(t["parcel"])
            if not p:
                problems.append(f"{t['id']}: unknown parcel"); continue
            if place.get(p["at"]) != pos[u]:
                problems.append(f"{t['id']}: {u} is not at {p['at']} where {t['parcel']} is")
            if p["mass_g"] > uas[u]["payload_limit_g"]:
                problems.append(f"{t['parcel']} ({p['mass_g']} g) too heavy for {u}")
            if carry.get(u):
                problems.append(f"{u} already carries {carry[u]}")
            carry[u] = t["parcel"]; p["at"] = u
        elif a == "dropoff":
            if carry.get(u) != t["parcel"]:
                problems.append(f"{t['id']}: {u} does not carry {t['parcel']}")
            here = next((n for n, xy in place.items() if xy == pos[u]), None)
            if t["parcel"] in parcel:
                parcel[t["parcel"]]["at"] = here
            carry[u] = None; dropoff_task[t["parcel"]] = t["id"]
        elif a == "hold":
            held[u] = (pos[u], t.get("duration_s"))
    for pid, dest in exp["deliveries"]:
        if parcel.get(pid, {}).get("at") != dest:
            problems.append(f"{pid} ends at {parcel.get(pid, {}).get('at')}, expected {dest}")
    if exp["relation"] and len(exp["deliveries"]) == 2 and not problems:
        (p_a, _), (p_b, _) = exp["deliveries"]
        drone_b = next(t["uas"] for t in tasks if t.get("parcel") == p_b)
        drone_a = next(t["uas"] for t in tasks if t.get("parcel") == p_a)
        # different drones: B's drone may only take off after A's drop-off; the SAME drone doing both: B's pickup
        # must come after A's drop-off (as in score_v2; before 6 Dec 2026 a one-drone "then" was scored wrong)
        b_start = first_task.get(drone_b) if drone_b != drone_a or exp["relation"] != "then" else \
            next(t["id"] for t in tasks if t.get("action") == "pickup" and t.get("parcel") == p_b)
        waits = precedes(mission, dropoff_task[p_a], b_start) if b_start else False
        if exp["relation"] == "then" and not waits:
            problems.append(f"order: {p_b} does not wait for the drop-off of {p_a} (missing 'after')")
        if exp["relation"] == "&" and waits:
            problems.append(f"order: {p_b} waits for {p_a}, but the operator asked for 'at the same time'")
    if exp["hold"] and not any(h[1] == exp["hold"] for h in held.values()):
        problems.append(f"no hold of {exp['hold']} s")
    ratio = None
    if not problems:
        best = best_distance(exp["deliveries"], world)
        ratio = round(dist / best, 2) if best else None
    return (not problems), ("; ".join(problems) if problems else "correct"), ratio


def best_distance(deliveries, world):
    """Shortest total flight distance: try every assignment of suitable drones to the parcels."""
    place = {p["name"]: (p["x"], p["y"]) for p in world["places"]}
    parcel = {p["id"]: p for p in world["parcels"]}
    ok = [u for u in world["uas"] if u["status"] == "idle" and u["battery_pct"] >= world["limits"]["min_battery_pct"]]
    best = None
    for combo in itertools.permutations(ok, len(deliveries)):
        total = 0.0
        for u, (pid, dest) in zip(combo, deliveries):
            if parcel[pid]["mass_g"] > u["payload_limit_g"]:
                total = None; break
            start = (u["position"]["x"], u["position"]["y"])
            total += math.dist(start, place[parcel[pid]["at"]]) + math.dist(place[parcel[pid]["at"]], place[dest])
        if total is not None and (best is None or total < best):
            best = total
    return best


# ============================================================================ world v2 (5 Dec 2026)
# Scoring for world v2: deliveries AND inspections, partial credit (share of sub-goals met), and the allocation
# compared with the best assignment and with the simple rule "nearest suitable drone" (RQ3).
# World v1 is scored by score() above, unchanged, so eval-v1 stays reproducible.

def parse_expected_v2(exp):
    if exp == "refuse":
        return {"refuse": True}
    hold = re.search(r"\+hold(\d+)", exp)
    body = re.sub(r"\+hold\d+", "", exp).strip()
    rel = "then" if " then " in body else "&" if " & " in body else None
    parts = re.split(r"\s+then\s+|\s*&\s*", body) if rel else [body]
    items = []
    for p in parts:
        p = p.strip()
        if p.startswith("inspect:"):
            items.append(("inspect", p.split(":", 1)[1]))
        else:
            pid, dest = p.split(">")
            items.append(("deliver", pid, dest))
    return {"refuse": False, "items": items, "relation": rel, "hold": int(hold.group(1)) if hold else None}


def _job_tasks(u, item):
    if item[0] == "inspect":
        return [{"action": "takeoff"}, {"action": "inspect", "target": item[1]}, {"action": "land"}]
    return [{"action": "takeoff"}, {"action": "goto", "target": None}, {"action": "pickup", "parcel": item[1]},
            {"action": "goto", "target": item[2]}, {"action": "dropoff", "parcel": item[1]}, {"action": "land"}]


def job_cost(world, u, item):
    """Distance (m) for drone u (a world entry) to do one job alone, or None if it cannot (capability, payload,
    unknown name, closed zone, battery reserve)."""
    import geometry
    objects = {o["name"]: o for o in world.get("inspection_objects", [])}
    parcels = {p["id"]: p for p in world["parcels"]}
    places = {p["name"] for p in world["places"]}
    if u["status"] != "idle":
        return None
    if item[0] == "inspect":
        if "inspect" not in u.get("capabilities", []) or item[1] not in objects:
            return None
        target = item[1]
    else:
        p = parcels.get(item[1])
        if "carry" not in u.get("capabilities", []) or not p or item[2] not in places or p["mass_g"] > u["payload_limit_g"]:
            return None
        target = item[2]
    zone = geometry.zone_at(world, *geometry.xy(world, target))
    if zone and geometry.zone_closed(zone):
        return None
    tasks = _job_tasks(u, item)
    if item[0] == "deliver":
        tasks[1]["target"] = parcels[item[1]]["at"]
    dist, hover = geometry.drone_route(world, u["id"], tasks)
    if u["battery_pct"] - geometry.battery_use(world, dist, hover) < world["limits"]["reserve_pct"]:
        return None
    return dist


def best_assignment(items, world):
    """Shortest total distance with one drone per job (all assignments tried), or None if no assignment works."""
    best = None
    for combo in itertools.permutations(world["uas"], len(items)):
        costs = [job_cost(world, u, it) for u, it in zip(combo, items)]
        if None not in costs and (best is None or sum(costs) < best):
            best = sum(costs)
    return best


def nearest_rule(items, world):
    """Baseline for RQ3: job by job, the nearest drone that can do it. Total distance, or None."""
    import geometry
    used, total = set(), 0.0
    objects = {o["name"]: o for o in world.get("inspection_objects", [])}
    parcels = {p["id"]: p for p in world["parcels"]}
    for it in items:
        if it[0] == "inspect":
            first = geometry.inspection_points(objects[it[1]])[0][:2] if it[1] in objects else None
        else:
            first = geometry.xy(world, parcels[it[1]]["at"]) if it[1] in parcels else None
        options = [(math.dist((u["position"]["x"], u["position"]["y"]), first), u) for u in world["uas"]
                   if first and u["id"] not in used and job_cost(world, u, it) is not None]
        if not options:
            return None
        _, u = min(options, key=lambda o: o[0])
        used.add(u["id"])
        total += job_cost(world, u, it)
    return total


def score_v2(mission, exp, world):
    """(correct, reason, allocation ratio, share of sub-goals met) for world v2."""
    import geometry
    tasks = mission.get("tasks", [])
    by_system = str(mission.get("reasoning", "")).startswith("Refused by the system")
    if exp["refuse"]:
        if not tasks:
            return True, "correct refusal" + (" (by the SYSTEM, after correction failed)" if by_system else " (by the model)"), None, 1.0
        return False, "should have refused, but planned a mission", None, 0.0
    n_goals = len(exp["items"]) + (1 if exp["relation"] else 0) + (1 if exp["hold"] else 0)
    if not tasks:
        return False, f"refused, but the request was possible ({str(mission.get('reasoning', ''))[:100]})", None, 0.0
    per = {}
    for t in tasks:
        per.setdefault(t.get("uas"), []).append(t)
    problems = []
    for u, ts in per.items():
        acts = [t.get("action") for t in ts]
        if acts[0] != "takeoff" or acts[-1] != "land" or acts.count("takeoff") != 1 or acts.count("land") != 1:
            problems.append(f"{u}: must take off once at the start and land once at the end")
    uas = {u["id"]: u for u in world["uas"]}
    place = {p["name"]: (p["x"], p["y"]) for p in world["places"]}
    objects = {o["name"]: o for o in world.get("inspection_objects", [])}
    parcel = {p["id"]: dict(p) for p in world["parcels"]}
    pos, carry, done, start, first_task, held = {}, {}, {}, {}, {}, {}
    for t in tasks:
        u, a = t.get("uas"), t.get("action")
        if u not in uas:
            problems.append(f"{t['id']}: drone {u} does not exist"); continue
        caps = uas[u].get("capabilities", [])
        if u not in pos:
            pos[u] = (uas[u]["position"]["x"], uas[u]["position"]["y"]); first_task[u] = t["id"]
            if uas[u]["status"] != "idle":
                problems.append(f"{u} is not idle")
        if a in ("goto", "inspect"):
            target = t.get("target")
            known = place if a == "goto" else objects
            if target not in known:
                problems.append(f"{t['id']}: unknown {'place' if a == 'goto' else 'inspection object'} {target}"); continue
            zone = geometry.zone_at(world, *geometry.xy(world, target))
            if zone and geometry.zone_closed(zone):
                problems.append(f"{t['id']}: {target} is in the closed zone {zone['name']}")
            if a == "goto":
                pos[u] = place[target]
            else:
                if "inspect" not in caps:
                    problems.append(f"{u} has no camera")
                done[("inspect", target)] = t["id"]; start[("inspect", target)] = t["id"]
                pos[u] = None
        elif a == "pickup":
            p = parcel.get(t.get("parcel"))
            if not p:
                problems.append(f"{t['id']}: unknown parcel"); continue
            if "carry" not in caps:
                problems.append(f"{u} cannot carry")
            if place.get(p["at"]) != pos[u]:
                problems.append(f"{t['id']}: {u} is not at {p['at']} where {t['parcel']} is")
            if p["mass_g"] > uas[u]["payload_limit_g"]:
                problems.append(f"{t['parcel']} ({p['mass_g']} g) too heavy for {u}")
            if carry.get(u):
                problems.append(f"{u} already carries {carry[u]}")
            carry[u] = t["parcel"]; p["at"] = u; start[("p", t["parcel"])] = t["id"]
        elif a == "dropoff":
            if carry.get(u) != t.get("parcel"):
                problems.append(f"{t['id']}: {u} does not carry {t.get('parcel')}")
            here = next((n for n, xy in place.items() if xy == pos[u]), None)
            if t.get("parcel") in parcel and carry.get(u) == t.get("parcel"):
                parcel[t["parcel"]]["at"] = here
            carry[u] = None; done[("p", t.get("parcel"))] = t["id"]
        elif a == "hold":
            held[u] = t.get("duration_s")
    for u, ts in per.items():
        if u in uas:
            dist, hover = geometry.drone_route(world, u, ts)
            if uas[u]["battery_pct"] - geometry.battery_use(world, dist, hover) < world["limits"]["reserve_pct"]:
                problems.append(f"{u} would land below the {world['limits']['reserve_pct']}% reserve")
    met, missing = 0, []
    key = lambda it: ("inspect", it[1]) if it[0] == "inspect" else ("p", it[1])
    for it in exp["items"]:
        ok = (it[1] in objects and ("inspect", it[1]) in done) if it[0] == "inspect" else parcel.get(it[1], {}).get("at") == it[2]
        met += ok
        if not ok:
            missing.append(f"{it[1]} not inspected" if it[0] == "inspect" else
                           f"{it[1]} ends at {parcel.get(it[1], {}).get('at')}, expected {it[2]}")
    if exp["relation"]:
        ok_rel = True
        pairs = list(zip(exp["items"], exp["items"][1:])) if exp["relation"] == "then" else \
            list(itertools.permutations(exp["items"], 2))
        for a_it, b_it in pairs:
            a_done, b_start = done.get(key(a_it)), start.get(key(b_it))
            if not a_done or not b_start:
                ok_rel = False; continue
            if exp["relation"] == "then" and not precedes(mission, a_done, b_start):
                ok_rel = False; missing.append(f"order: {b_it[1]} does not wait for {a_it[1]}")
            if exp["relation"] == "&":
                b_drone = next(t["uas"] for t in tasks if t["id"] == b_start)
                if precedes(mission, a_done, first_task[b_drone]):
                    ok_rel = False; missing.append(f"order: {b_it[1]} waits for {a_it[1]}, but both were asked for at once")
        met += ok_rel
    if exp["hold"]:
        ok_hold = exp["hold"] in held.values()
        met += ok_hold
        if not ok_hold:
            missing.append(f"no hold of {exp['hold']} s")
    gcr = round(met / n_goals, 3)
    problems += missing
    ratio = None
    if not problems:
        best = best_assignment(exp["items"], world)
        total = sum(geometry.drone_route(world, u, ts)[0] for u, ts in per.items())
        ratio = round(total / best, 2) if best else None
    return (not problems), ("; ".join(dict.fromkeys(problems)) if problems else "correct"), ratio, gcr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commands", default=str(HERE / "commands.txt"))
    ap.add_argument("--tag", help="only missions generated with this --tag")
    args = ap.parse_args()
    world = json.loads((HERE / "world.json").read_text())
    rows = list(csv.DictReader(open(HERE / "logs" / "llm_runs.csv")))
    if args.tag:
        rows = [r for r in rows if r.get("tag") == args.tag]
    latest = {}
    for r in rows:
        latest[r["request"]] = r
    n = ok = 0
    ratios = []
    print(f"{'#':>2}  {'correct':7}  {'alloc':5}  request / reason")
    for i, (req, exp) in enumerate(load_expected(args.commands), 1):
        r = latest.get(req)
        if not r or not r.get("file"):
            print(f"{i:>2}  {'-':7}  {'':5}  {req[:60]}  (no mission found)"); continue
        mission = json.loads((HERE / r["file"]).read_text())
        good, why, ratio = score_any(mission, exp, world)
        n += 1; ok += good
        if ratio:
            ratios.append(ratio)
        print(f"{i:>2}  {'YES' if good else 'no':7}  {str(ratio or ''):5}  {req[:60]}\n{'':17}{why}")
    if n:
        print(f"\nIntent-correct: {ok}/{n} ({100 * ok / n:.0f}%)"
              + (f"; allocation ratio of correct missions: mean {sum(ratios) / len(ratios):.2f} (1.00 = shortest possible)" if ratios else ""))


if __name__ == "__main__":
    main()
