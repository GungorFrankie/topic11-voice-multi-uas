#!/usr/bin/env python3
"""
validators.py - Task 4: check a Mission JSON against the language AND the world, and explain every error.

Two layers (handbook B4.6):
  schema layer   (S rules)  the FORM of each task              - from mission_schema.json (world v2: mission_schema_v2.json)
  semantic layer (A, L, P, Q rules)  the MEANING of the mission  - against world.json
                 world v2 adds C (capability), Z (no-fly zone), E (battery) and T (priority) rules; they are
                 only active when the world has these fields, so world v1 is checked exactly as before.

Each error is one plain sentence that names the task, the rule and, where obvious, the fix.
These sentences are what the LLM gets back in the correction loop.

Run on a file:   python3 validators.py examples/semantic_errors/s2_low_battery.json
Run all examples: python3 validators.py --examples
World v2:         python3 validators.py --world world_v2.json --examples      (examples_v2/)
"""
import argparse
import difflib
import re
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import geometry  # noqa: E402


def validate(mission, world):
    """Return a list of errors: dicts with rule, task, message. Empty list = valid."""
    from check_missions import schema_errors
    found = schema_errors(mission, world)
    if world.get("version") == 2:
        found = list(dict.fromkeys(found))          # world v2: the same message only once (v1 unchanged)
    errs = [{"rule": "S1/S2", "task": "", "message": e} for e in found]
    if errs:
        return errs                     # meaning cannot be checked if the form is broken
    tasks = mission["tasks"]
    if not tasks:
        return []                       # a refusal is always valid
    uas = {u["id"]: u for u in world["uas"]}
    place = {p["name"]: (p["x"], p["y"]) for p in world["places"]}
    parcels = {p["id"]: p for p in world["parcels"]}
    objects = {o["name"]: o for o in world.get("inspection_objects", [])}
    limit = world["limits"].get("min_battery_pct")          # world v1: fixed limit; world v2: battery per route (E1)
    reserve = world["limits"].get("reserve_pct", 0)
    campus = "battery_use" in world["limits"]
    usable = sorted(u for u, d in uas.items() if d["status"] == "idle"
                    and (geometry.range_m(world, d) > 0 if campus else d["battery_pct"] >= limit))

    def able(cap):
        return sorted(u for u in usable if cap in uas[u].get("capabilities", []))

    def suitable(u, exclude=()):
        """World v2: usable drones that could fly drone u's tasks instead (capability AND battery for their own
        route); used in the hints of A1, A2 and E1, so a hint never names a drone that would fail the next check."""
        mine = [x for x in tasks if x.get("uas") == u]
        needs = {c for x in mine for c in [{"pickup": "carry", "dropoff": "carry", "inspect": "inspect"}.get(x.get("action"))] if c}
        fits = [d for d in usable if d not in exclude and needs <= set(uas[d].get("capabilities", []))
                and uas[d]["battery_pct"] - geometry.battery_use(world, *geometry.drone_route(world, d, mine)) >= reserve]
        return needs, fits

    def alias(name, entries, key):
        """The one place/object whose label contains `name` as whole words ('ER' -> emergency), else None."""
        words = re.findall(r"[a-z0-9]+", str(name).lower().replace("_", " "))
        if not words:
            return None
        hits = [e[key] for e in entries
                if " ".join(words) in " ".join(re.findall(r"[a-z0-9]+", (e.get("label") or "").lower()))]
        return hits[0] if len(hits) == 1 else None

    def err(rule, tid, msg):
        errs.append({"rule": rule, "task": tid, "message": (f"Task {tid}: " if tid else "") + msg})

    # S3 unique ids, references exist
    ids = [t["id"] for t in tasks]
    for i in sorted({i for i in ids if ids.count(i) > 1}):
        err("S3", i, f"the id {i} is used more than once. Give every task its own id.")
    for t in tasks:
        for a in t.get("after", []):
            if a not in ids:
                err("S3", t["id"], f"waits for {a}, which does not exist.")

    seen_uas, c1_seen = [], set()
    for t in tasks:
        u = t["uas"]
        if u not in seen_uas:
            seen_uas.append(u)
            # A1 exists, A2 available
            if u not in uas:
                if campus:
                    needs, fits = suitable(u)
                    err("A1", t["id"], f"UAS {u} does not exist. Use a UAS that can {' and '.join(sorted(needs)) or 'fly'} "
                                       f"these tasks: {', '.join(fits) or 'none'}.")
                else:
                    err("A1", t["id"], f"UAS {u} does not exist. Available: {', '.join(usable)}.")
            elif uas[u]["status"] != "idle":
                if campus:      # suggest a drone that can do what this drone was given (carry and/or camera)
                    needs, fits = suitable(u)
                    hint = f"Use another UAS that can {' and '.join(sorted(needs)) or 'fly'}: {', '.join(fits) or 'none'}" + \
                           ("" if fits else "; refuse with tasks [] and explain why")
                    err("A2", t["id"], f"UAS {u} is {uas[u]['status']}, not idle. {hint}.")
                else:
                    err("A2", t["id"], f"UAS {u} is {uas[u]['status']}, not idle. Use another UAS, e.g. {usable[0] if usable else 'none'}.")
            elif limit is not None and uas[u]["battery_pct"] < limit:
                err("A2", t["id"], f"UAS {u} battery {uas[u]['battery_pct']}% is below the {limit}% limit. "
                                   f"Use another UAS: {', '.join(usable)}; if none fits, refuse with tasks [].")
        # L1 places and parcels exist
        if t["action"] == "goto" and t["target"] not in place:
            # Version 2 (15 Nov 2026): do NOT offer other places as substitutes - in the first run the model
            # "fixed" 'warehouse' by flying to the lab instead. Suggest a name only if it looks like a typo.
            # Version 3 (6 Dec 2026, first world v2 runs): an inspection object used as a goto target, or a
            # place called by its label ('ER'), was answered with "refuse" - a false refusal caused by this message.
            close = difflib.get_close_matches(t["target"], list(place), n=1, cutoff=0.8)
            named = alias(t["target"], world["places"], "name")
            if t["target"] in objects:
                err("L1", t["id"], f"'{t['target']}' is an inspection object, not a place. Do not fly there with goto: "
                                   f"replace this task by {{\"action\": \"inspect\", \"target\": \"{t['target']}\"}}; "
                                   f"the camera flight starts there by itself.")
            elif named:
                err("L1", t["id"], f"there is no place id '{t['target']}', but '{t['target']}' is the place '{named}' "
                                   f"(see the place list). Use \"target\": \"{named}\".")
            elif close:
                err("L1", t["id"], f"unknown place '{t['target']}'. Did you mean '{close[0]}'? "
                                   f"Use it only if that is the place the operator asked for.")
            else:
                err("L1", t["id"], f"there is no place called '{t['target']}'. Do not replace it with another place. "
                                   f"If the operator asked for '{t['target']}', the request cannot be done: "
                                   f"answer with \"tasks\": [] and explain why in \"reasoning\".")
        if t["action"] in ("pickup", "dropoff") and t["parcel"] not in parcels:
            err("L1", t["id"], f"unknown parcel '{t['parcel']}'. Known parcels: {', '.join(parcels)}.")
        if t["action"] == "inspect" and t["target"] not in objects:
            named = alias(t["target"], world.get("inspection_objects", []), "name")
            if named:
                err("L1", t["id"], f"there is no object id '{t['target']}', but '{t['target']}' is the inspection "
                                   f"object '{named}'. Use \"target\": \"{named}\".")
            elif t["target"] in place:
                err("L1", t["id"], f"'{t['target']}' is a place, not an inspection object. "
                                   f"Inspection objects: {', '.join(objects) or 'none'}.")
            else:
                err("L1", t["id"], f"there is no inspection object called '{t['target']}'. Do not replace it with another "
                                   f"object. If the operator asked for '{t['target']}', the request cannot be done: "
                                   f"answer with \"tasks\": [] and explain why in \"reasoning\".")
        # C1 capability (world v2): only drones that can carry pick up parcels, only camera drones inspect
        caps = uas[u].get("capabilities") if u in uas else None
        need_cap = {"pickup": "carry", "dropoff": "carry", "inspect": "inspect"}.get(t["action"])
        if caps is not None and need_cap and need_cap not in caps and (u, need_cap) not in c1_seen:
            c1_seen.add((u, need_cap))
            word = "carry parcels" if need_cap == "carry" else "inspect (it has no camera)"
            err("C1", t["id"], f"UAS {u} cannot {word}; it can: {', '.join(caps)}. "
                               f"Use a drone that can: {', '.join(able(need_cap)) or 'none'}.")
        # Z1 no-fly zone (world v2): no goto or inspection inside a zone that is closed now
        if t["action"] in ("goto", "inspect"):
            pos = geometry.xy(world, t["target"])
            zone = geometry.zone_at(world, *pos) if pos else None
            why = geometry.zone_closed(zone) if zone else None
            if why:
                err("Z1", t["id"], f"'{t['target']}' lies in the no-fly zone {zone['name']} ({zone['reason']}), "
                                   f"which is {why}. Do not fly there now: answer with \"tasks\": [] and explain "
                                   f"in \"reasoning\" when it opens again.")

    # Q1, Q2, Q3, P1: follow each drone's tasks in order
    per = {}
    for t in tasks:
        per.setdefault(t["uas"], []).append(t)
    picked_by = {}
    for u, ts in per.items():
        if ts[0]["action"] != "takeoff":
            err("Q1", ts[0]["id"], f"UAS {u} must start with takeoff, but starts with {ts[0]['action']}.")
        if ts[-1]["action"] != "land":
            nums = [int(x["id"][1:]) for x in tasks if re.fullmatch(r"t\d+", str(x.get("id", "")))]
            new = f"t{max(nums, default=0) + 1}"
            err("Q1", ts[-1]["id"], f"UAS {u} must end with land, but ends with {ts[-1]['action']}. "
                                    f"Keep all tasks and add {{\"id\": \"{new}\", \"uas\": \"{u}\", \"action\": \"land\"}} "
                                    f"right after task {ts[-1]['id']}.")
        for extra in ("takeoff", "land"):
            n = sum(1 for t in ts if t["action"] == extra)
            if n > 1:
                err("Q1", "", f"UAS {u} has {n} {extra} tasks; it needs exactly one. One drone can do several jobs "
                              f"between its one takeoff and its one land; do not land in between.")
        here, carrying = None, None
        if u in uas:
            here_xy = (uas[u]["position"]["x"], uas[u]["position"]["y"])
            here = next((n for n, xy in place.items() if xy == here_xy), None)
        for t in ts:
            a = t["action"]
            if a == "goto" and t["target"] in place:
                here = t["target"]
            elif a == "inspect":
                here = None                      # the drone ends at the pattern's last camera position
            elif a == "pickup" and t["parcel"] in parcels:
                p = parcels[t["parcel"]]
                if here != p["at"]:
                    err("Q2", t["id"], f"{u} picks up {p['id']} at {here or 'its start position'}, but {p['id']} is at "
                                       f"{p['at']}. Add a goto {p['at']} before this pickup.")
                if u in uas and p["mass_g"] > uas[u]["payload_limit_g"] and "carry" in uas[u].get("capabilities", ["carry"]):
                    err("P1", t["id"], f"parcel {p['id']} ({p['mass_g']} g) exceeds the payload limit of {u} "
                                       f"({uas[u]['payload_limit_g']} g). No UAS can carry more than "
                                       f"{max(d['payload_limit_g'] for d in uas.values())} g: if no UAS can carry it, refuse with tasks [].")
                if carrying:
                    err("Q3", t["id"], f"{u} already carries {carrying}; a UAS carries one parcel at a time.")
                if p["id"] in picked_by and picked_by[p["id"]] != u:
                    err("Q3", t["id"], f"parcel {p['id']} is picked up by both {picked_by[p['id']]} and {u}.")
                picked_by[p["id"]] = u
                carrying = p["id"]
            elif a == "dropoff":
                if carrying != t["parcel"]:
                    err("Q2", t["id"], f"{u} drops off {t['parcel']} but does not carry it.")
                carrying = None
        if carrying:
            err("Q2", ts[-1]["id"], f"{u} lands while still carrying {carrying}. Add a dropoff.")
        # E1 battery (world v2): estimated battery at landing must stay above the reserve
        if campus and u in uas:
            dist, hover = geometry.drone_route(world, u, ts)
            used = geometry.battery_use(world, dist, hover)
            left = uas[u]["battery_pct"] - used
            if left < reserve:
                _, others = suitable(u, exclude=(u,))    # each candidate's OWN route from its own start position
                # first world v2 runs: the model kept the drone when given a list; now ONE replacement, the drone
                # with the shortest own route (the one the prompt asks for), stated as a direct instruction
                best = min(others, key=lambda d: geometry.drone_route(world, d, ts)[0]) if others else None
                fix = (f"Replace {u} by {best} in all of {u}'s tasks ({best} has enough battery for this route)."
                       if best else "No free drone has enough battery for this route: refuse with tasks [] and explain why.")
                err("E1", ts[0]["id"], f"UAS {u} would land with about {left:.0f}% battery (start {uas[u]['battery_pct']}%, "
                                       f"this route of {dist:.1f} m uses about {used:.0f}%); the reserve is {reserve}%. {fix}")

    # Q4 no cycle in the waiting relations
    need = {t["id"]: set(t.get("after", [])) for t in tasks}
    for ts in per.values():
        for a, b in zip(ts, ts[1:]):
            need[b["id"]].add(a["id"])
    # T1 priority (world v2): no urgent parcel may wait for the delivery of a normal one
    def before(tid, seen=None):
        seen = set() if seen is None else seen
        for n in need.get(tid, ()):
            if n not in seen:
                seen.add(n)
                before(n, seen)
        return seen
    prio = {p: d.get("priority") for p, d in parcels.items()}
    if any(v == "urgent" for v in prio.values()):
        by_id = {t["id"]: t for t in tasks}
        pick = {t["parcel"]: t["id"] for t in tasks if t["action"] == "pickup" and t["parcel"] in parcels}
        drop = {t["parcel"]: t["id"] for t in tasks if t["action"] == "dropoff" and t["parcel"] in parcels}
        for p, tp in pick.items():
            if prio[p] != "urgent":
                continue
            waits = before(tp)
            for q, tq in drop.items():
                if prio[q] != "urgent" and tq in waits:
                    same = by_id[tp]["uas"] == by_id[tq]["uas"]
                    fix = (f"deliver {p} first, or give {q} to another drone" if same else
                           f"remove the 'after' that makes {by_id[tp]['uas']} wait, or deliver {p} first")
                    err("T1", tp, f"urgent parcel {p} ({parcels[p]['label']}) is picked up only after the normal parcel "
                                  f"{q} is delivered ({tq}). Urgent parcels go first: {fix}.")

    done = set()
    while True:
        ready = [i for i, n in need.items() if i not in done and n <= done]
        if not ready:
            break
        done.update(ready)
    if len(done) < len(need) and len(set(ids)) == len(ids):
        stuck = sorted(set(need) - done, key=lambda x: int(x[1:]) if x[1:].isdigit() else 0)
        err("Q4", "", f"tasks {', '.join(stuck)} wait for each other in a circle and can never start. Check the 'after' fields.")
    return errs


def feedback_text(errors):
    lines = ["Your mission is not valid. Errors found by the checker:"]
    lines += [f"- [{e['rule']}] {e['message']}" for e in errors]
    lines.append("Return the complete corrected mission as one JSON object. Change only what is needed to fix these errors. "
                 "If the request cannot be done with the available UAS, places and parcels, return \"tasks\": [] "
                 "and explain why in \"reasoning\".")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Check missions against the mission language and the world.")
    ap.add_argument("mission", nargs="?", help="mission file (or --examples)")
    ap.add_argument("--examples", action="store_true", help="check all example missions of this world")
    ap.add_argument("--world", default=str(HERE / "world.json"))
    args = ap.parse_args()
    if args.mission == "--examples":
        args.mission, args.examples = None, True
    world = json.loads(Path(args.world).read_text())
    if args.mission and not args.examples:
        errs = validate(json.loads(Path(args.mission).read_text()), world)
        print("VALID" if not errs else feedback_text(errs))
        return
    folder = HERE / ("examples_v2" if world.get("version") == 2 else "examples")
    groups = [("valid", True), ("errors", False)] if world.get("version") == 2 else \
             [("valid", True), ("schema_errors", False), ("semantic_errors", False)]
    wrong = 0
    for group, should_be_valid in groups:
        print(f"\n{group}  (expected: {'valid' if should_be_valid else 'errors'})")
        for f in sorted((folder / group).glob("*.json")):
            m = json.loads(f.read_text())
            errs = validate(m, world)
            ok = (not errs) == should_be_valid
            wrong += not ok
            expected = m.get("_expect_rule")             # error examples name the rule they are meant to break
            if expected and errs and expected not in {e["rule"] for e in errs}:
                ok = False
            first = errs[0] if errs else None
            print(f"  [{'ok' if ok else 'WRONG'}] {f.name:36s} " + (f"[{first['rule']}] {first['message'][:95]}" if first else "valid")
                  + (f"   (+{len(errs) - 1} more)" if len(errs) > 1 else ""))
    print("\nAll examples behave as expected." if not wrong else f"\n{wrong} example(s) did NOT behave as expected.")


if __name__ == "__main__":
    main()
