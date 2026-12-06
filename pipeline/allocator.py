#!/usr/bin/env python3
"""
allocator.py - the "LLM + allocator" setting (RQ3, world v2).

The language model decides WHAT has to be done (which parcels go where, which objects are inspected, in which order);
this code decides WHICH DRONE does it. eval-v2 showed why: the model's drone choices flew 19 % further than the best
assignment, and it sometimes kept a drone that could not do the job through all correction rounds, while the simple
rule "nearest suitable drone" was almost always the best.

How it works:
  1. The model's mission is split into chains: all tasks of one drone, in order (one chain can hold several jobs).
  2. A drone named in the request ("use cf238 ...") keeps its chain; the validators then decide whether it may fly.
  3. Every other chain gets the drone that can do it (camera / carry, payload, idle, battery reserve over the whole
     route of this chain) with the smallest total flight distance; all assignments are tried (fine for 8 drones).
  4. Task ids, order and 'after' stay as the model wrote them; only the "uas" fields change.
  5. If no assignment works, the mission is returned unchanged: the validators refuse it or send feedback (fail closed).
  6. Only complete chains are moved (exactly one takeoff first, exactly one land last). If any chain is incomplete,
     the mission is returned unchanged, so the validators report the model's own mistake. (Moving a stray "land"
     of a non-existent drone to a real one hid the real error and made corrections loop; fixed 6 Dec 2026.)

Refusals (empty task lists) are not touched. World v1 is not supported (identical drones, nothing to allocate).
"""
import itertools
import re

import geometry

NEEDS = {"pickup": "carry", "dropoff": "carry", "inspect": "inspect"}


def chains(mission):
    """Tasks grouped by drone, in the order the drones first appear."""
    out = {}
    for t in mission.get("tasks", []):
        out.setdefault(t.get("uas"), []).append(t)
    return out


def complete(chain):
    acts = [t.get("action") for t in chain]
    return len(acts) >= 2 and acts[0] == "takeoff" and acts[-1] == "land" \
        and acts.count("takeoff") == 1 and acts.count("land") == 1


def named_drones(request, world):
    ids = {u["id"] for u in world["uas"]}
    return {d for d in re.findall(r"cf\d{3}", request.lower()) if d in ids}


def chain_cost(world, uas, chain):
    """Flight distance if drone `uas` (a world entry) flies this chain, or None if it cannot."""
    caps = set(uas.get("capabilities", []))
    parcels = {p["id"]: p for p in world["parcels"]}
    objects = {o["name"] for o in world.get("inspection_objects", [])}
    places = {p["name"] for p in world["places"]}
    if uas["status"] != "idle":
        return None
    for t in chain:
        need = NEEDS.get(t.get("action"))
        if need and need not in caps:
            return None
        if t.get("action") == "pickup":
            p = parcels.get(t.get("parcel"))
            if not p or p["mass_g"] > uas["payload_limit_g"]:
                return None
        if t.get("action") == "goto" and t.get("target") not in places:
            return None
        if t.get("action") == "inspect" and t.get("target") not in objects:
            return None
    dist, hover = geometry.drone_route(world, uas["id"], chain)
    if uas["battery_pct"] - geometry.battery_use(world, dist, hover) < world["limits"]["reserve_pct"]:
        return None
    return dist


def allocate(mission, world, request=""):
    """Return (mission with drones chosen by code, short note). The input mission is not changed."""
    if world.get("version") != 2 or not mission or not mission.get("tasks"):
        return mission, "nothing to allocate"
    if not isinstance(mission["tasks"], list) or not all(isinstance(t, dict) for t in mission["tasks"]):
        return mission, "malformed task list; left to the validators"
    groups = chains(mission)
    if not all(complete(c) for c in groups.values()):
        return mission, "incomplete chain; drones kept so the validators report the model's mistake"
    fixed = named_drones(request, world)
    free_chains = [u for u in groups if u not in fixed]
    pool = [u for u in world["uas"] if u["id"] not in fixed]
    best = None
    for combo in itertools.permutations(pool, len(free_chains)):
        costs = [chain_cost(world, d, groups[c]) for d, c in zip(combo, free_chains)]
        if None not in costs and (best is None or sum(costs) < best[0]):
            best = (sum(costs), combo)
    if best is None:
        return mission, "no feasible assignment; left to the validators"
    new_id = {c: d["id"] for c, d in zip(free_chains, best[1])}
    out = dict(mission)
    out["tasks"] = [dict(t, uas=new_id.get(t.get("uas"), t.get("uas"))) for t in mission["tasks"]]
    changed = {c: n for c, n in new_id.items() if c != n}
    note = ("drones kept" if not changed else "reassigned " + ", ".join(f"{c}->{n}" for c, n in changed.items()))
    if fixed & set(groups):
        note += f"; named in the request, kept: {', '.join(sorted(fixed & set(groups)))}"
    return out, note
