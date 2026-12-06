#!/usr/bin/env python3
"""
geometry.py - shared geometry for World 2: where things are, how far a drone flies, how much battery it uses.

Used by the validators (rule E1), the prompt (range per drone) and, later, by scoring and the compiler, so that
all of them compute distances and battery use the same way.

Battery model (World 2, test values): battery used = takeoff/landing + per metre flown + per second hovering.
It is a planning estimate, not a physical model; the simulator itself has no battery drain.
"""
import math


def xy(world, name):
    """Position (x, y) of a named place or inspection object, or None."""
    for p in world.get("places", []):
        if p["name"] == name:
            return (p["x"], p["y"])
    for o in world.get("inspection_objects", []):
        if o["name"] == name:
            return (o["x"], o["y"])
    return None


def inspection_points(obj):
    """Camera positions (x, y, z) of an inspection object's standard pattern, in flight order."""
    pat = obj["pattern"]
    if pat["type"] == "points":
        return [tuple(p) for p in pat["points"]]
    if pat["type"] == "orbit":
        n, r = pat["points"], pat["radius_m"]
        return [(round(obj["x"] + r * math.cos(2 * math.pi * k / n), 3),
                 round(obj["y"] + r * math.sin(2 * math.pi * k / n), 3), pat["z_m"]) for k in range(n + 1)]   # closed
    raise ValueError(f"unknown pattern type {pat['type']}")


def inspection_cost(obj):
    """(path length in m along the pattern, hover time in s) for one inspection, from its first camera position."""
    pts = inspection_points(obj)
    length = sum(math.dist(a[:2], b[:2]) for a, b in zip(pts, pts[1:]))
    n_stops = len(pts) - 1 if obj["pattern"]["type"] == "orbit" else len(pts)
    return length, n_stops * obj["pattern"]["dwell_s"]


def drone_route(world, uas_id, tasks):
    """Distance (m) and hover time (s) of one drone's tasks, starting at its start position
    (and, if the world says return_to_start, ending there again)."""
    u = next(d for d in world["uas"] if d["id"] == uas_id)
    here = (u["position"]["x"], u["position"]["y"])
    service = world["limits"].get("service_s", 3)
    objects = {o["name"]: o for o in world.get("inspection_objects", [])}
    dist, hover = 0.0, 0.0
    for t in tasks:
        a = t["action"]
        if a == "goto":
            dest = xy(world, t["target"])
            if dest:
                dist += math.dist(here, dest)
                here = dest
        elif a == "inspect" and t["target"] in objects:
            obj = objects[t["target"]]
            pts = inspection_points(obj)
            length, dwell = inspection_cost(obj)
            cruise = world["limits"].get("default_altitude_m", 0.5)
            dist += math.dist(here, pts[0][:2]) + length + abs(pts[0][2] - cruise) + abs(pts[-1][2] - cruise)
            hover += dwell                                   # (climb to the camera height and back down included)
            here = pts[-1][:2]
        elif a in ("pickup", "dropoff"):
            hover += service
        elif a == "hold":
            hover += t.get("duration_s", 0)
    if world["limits"].get("return_to_start") and tasks:      # World 2: back to the start position, land there
        home = u.get("home", u["position"])                   # 'home' only when planned from the simulator's positions
        dist += math.dist(here, (home["x"], home["y"]))
    return dist, hover


def battery_use(world, dist_m, hover_s):
    b = world["limits"]["battery_use"]
    return b["takeoff_land_pct"] + b["per_m_pct"] * dist_m + b["per_hover_s_pct"] * hover_s


def range_m(world, u):
    """How far a drone can still fly (no hovering) and land with the reserve; 0 if it cannot even take off and land."""
    b, lim = world["limits"]["battery_use"], world["limits"]
    return max(0.0, (u["battery_pct"] - lim["reserve_pct"] - b["takeoff_land_pct"]) / b["per_m_pct"])


def zone_at(world, x, y):
    """The no-fly zone that contains (x, y), or None."""
    for z in world.get("no_fly_zones", []):
        if z["x_min"] <= x <= z["x_max"] and z["y_min"] <= y <= z["y_max"]:
            return z
    return None


def zone_closed(z):
    """Text if the zone is closed now (at mission start), else None."""
    if z.get("closed") == "always":
        return "closed at all times"
    if z.get("closed_until_s", 0) > 0:
        return f"closed until t = {z['closed_until_s']} s"
    return None
