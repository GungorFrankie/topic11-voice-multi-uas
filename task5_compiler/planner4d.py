#!/usr/bin/env python3
"""
planner4d.py - Task 5, phase B: Mission JSON -> verified 4D trajectories.

    Mission JSON (WHAT) + world.json
        -> legs        every 'goto' becomes one planner agent with a start time
        -> 4DPlanning  writes .3dmap / .3dscen, runs preflight_plan, reads the paths
        -> verify      OUR OWN separation check over the whole timeline of every drone
        -> repair      conflict? delay the later leg by a few steps and plan again
        -> output      timed waypoints per drone (metres, seconds) or REFUSED (fail closed)

Why our own check: on 20 Nov 2026 we found that 4DPlanning can report "0 colliding pairs"
while its path file still puts two drones in the same cube at the same time
(two crossing drones, both start time 0). The planner is therefore used to generate paths,
and the decision "safe or not" is made here.

World 2 (5 Dec 2026): 'inspect' becomes one leg per camera position with a hover at each; inspection objects
become obstacles; no-fly zones closed "always" become obstacles, zones closed for a time window become 4DPlanning
no-fly zones with that window. The own check also tests every cell against obstacles and closed zones.
World 1 has none of these, so it is compiled exactly as before.
Return to start (6 Dec 2026): if the world says return_to_start (World 2), every drone flies back to its start
position before it lands; the return is an ordinary leg, planned and checked like all others.
--return-home (World 1): after the mission, a second plan flies every drone that landed elsewhere back to its start
position (trajectories_return.json). All drones start it on the ground, so a drone that has to give way waits on the
ground. Drones back at their start can fly the next mission without restarting the simulator.
Buildings (World 2, 6 Dec 2026): 'buildings' in the world file are obstacles up to their height, like inspection objects.

Run:
    python3 planner4d.py ../pipeline/examples/valid/v2_two_deliveries_then.json \
        --planner ~/4DPlanning/preflight_plan
    python3 planner4d.py ../pipeline/examples_v2/valid/v3_delivery_and_inspection.json \
        --world ../pipeline/world_v2.json --planner ~/4DPlanning/preflight_plan
    python3 planner4d.py MISSION.json --planner straight      # no 4DPlanning: straight-line legs
Options: --sep 0.3 (minimum distance in m), --res (cube size; the time step follows from it), --max-repairs, --out DIR, --plot
"""
import argparse
import itertools
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORLD = HERE.parent / "pipeline" / "world.json"
sys.path.insert(0, str(HERE.parent / "pipeline"))

# ---------------------------------------------------------------- grid and time (see README)
HALL = dict(xmin=-2.0, xmax=2.0, ymin=-2.0, ymax=2.0, zmax=1.5)
RES = 0.1                      # [m] edge of one cube (voxel)
CRUISE_SPEED = 0.25            # [m/s] same as fly_mission.py
CRUISE_Z = 0.5                 # [m] cruise altitude of all legs (the planner separates in 3D itself)
TAKEOFF_S, SERVICE_S, LAND_S = 3.0, 3.0, 3.0
PLAN_RADIUS = 1                # [cubes] radius given to the planner (its units are not documented)


class Grid:
    def __init__(self, res):
        self.res = res
        self.nx = int(round((HALL["xmax"] - HALL["xmin"]) / res)) + 1
        self.ny = int(round((HALL["ymax"] - HALL["ymin"]) / res)) + 1
        self.nz = int(round(HALL["zmax"] / res)) + 1

    def cell(self, x, y, z):
        c = (int(round((x - HALL["xmin"]) / self.res)), int(round((y - HALL["ymin"]) / self.res)),
             int(round(z / self.res)))
        if not (0 <= c[0] < self.nx and 0 <= c[1] < self.ny and 0 <= c[2] < self.nz):
            raise ValueError(f"point ({x}, {y}, {z}) is outside the hall")
        return c

    def metres(self, c):
        return (round(HALL["xmin"] + c[0] * self.res, 3), round(HALL["ymin"] + c[1] * self.res, 3),
                round(c[2] * self.res, 3))


# ---------------------------------------------------------------- 1  mission -> per-drone task lists and legs
def build_program(mission, world, grid, steps):
    """Per drone: the ordered task list, with every goto turned into a leg (start cell, goal cell).
    An inspect becomes one leg per camera position, each followed by a hover (the object's dwell time);
    a last item with the task's own id marks the end of the inspection, so 'after' can wait for it."""
    place = {p["name"]: (p["x"], p["y"]) for p in world["places"]}
    objects = {o["name"]: o for o in world.get("inspection_objects", [])}
    pos = {u["id"]: (u["position"]["x"], u["position"]["y"], CRUISE_Z) for u in world["uas"]}
    # where "back to start" goes: the start position of the world file, also when the mission starts elsewhere
    start = {u["id"]: (u.get("home", u["position"])["x"], u.get("home", u["position"])["y"], CRUISE_Z) for u in world["uas"]}
    program, legs = {}, []
    for t in mission["tasks"]:
        u = t["uas"]
        prog = program.setdefault(u, {"tasks": [], "here": pos[u]})
        item = {"id": t["id"], "action": t["action"], "after": t.get("after", [])}
        if t["action"] == "inspect":
            import geometry
            obj = objects[t["target"]]
            pts = geometry.inspection_points(obj)
            stops = len(pts) - 1 if obj["pattern"]["type"] == "orbit" else len(pts)
            dwell = max(1, round(obj["pattern"]["dwell_s"] / steps["dt"]))
            for k, pt in enumerate(pts):
                leg_item = {"id": f"{t['id']}.{k}", "action": "goto", "after": item["after"] if k == 0 else [],
                            "leg": len(legs)}
                legs.append({"uas": u, "task": leg_item["id"], "target": f"{obj['name']}#{k}",
                             "start": grid.cell(*prog["here"]), "goal": grid.cell(*pt)})
                prog["tasks"].append(leg_item)
                prog["here"] = tuple(pt)
                if k < stops:
                    prog["tasks"].append({"id": f"{t['id']}.{k}h", "action": "camera", "after": [], "hold": dwell,
                                          "camera": {"object": obj["name"], "x": pt[0], "y": pt[1], "z": pt[2]}})
            item["hold"] = 0
            prog["tasks"].append(item)
            continue
        if t["action"] == "goto":
            a, b = prog["here"], (*place[t["target"]], CRUISE_Z)
            item["leg"] = len(legs)
            legs.append({"uas": u, "task": t["id"], "target": t["target"],
                         "start": grid.cell(*a), "goal": grid.cell(*b)})
            prog["here"] = b
        elif t["action"] in ("takeoff",):
            item["hold"] = steps["takeoff"]
        elif t["action"] in ("pickup", "dropoff"):
            item["hold"] = steps["service"]
        elif t["action"] == "hold":
            item["hold"] = max(1, round(t["duration_s"] / steps["dt"]))
        elif t["action"] == "land":
            item["hold"] = steps["land"]
            home = start[u]
            if world.get("limits", {}).get("return_to_start") and grid.cell(*prog["here"]) != grid.cell(*home):
                # World 2: fly back to the start position first; the landing then happens there
                prog["tasks"].append({"id": f"{t['id']}.home", "action": "goto", "after": item["after"], "leg": len(legs)})
                legs.append({"uas": u, "task": f"{t['id']}.home", "target": "start position",
                             "start": grid.cell(*prog["here"]), "goal": grid.cell(*home)})
                prog["here"] = home
                item["after"] = []
        prog["tasks"].append(item)
    for u, prog in program.items():
        prog["home"] = grid.cell(*pos[u])
        prog["first_leg"] = next((it["leg"] for it in prog["tasks"] if "leg" in it), None)
    return program, legs


def airspace(world, grid, dt):
    """Cells the drones must not enter: obstacles (inspection objects, buildings, zones closed at all times) and
    time-limited zones as (cells, first step, end step). World 1 has neither."""
    def cells_in(x_min, x_max, y_min, y_max, z_top):
        i0, i1 = math.ceil((x_min - HALL["xmin"]) / grid.res - 1e-9), math.floor((x_max - HALL["xmin"]) / grid.res + 1e-9)
        j0, j1 = math.ceil((y_min - HALL["ymin"]) / grid.res - 1e-9), math.floor((y_max - HALL["ymin"]) / grid.res + 1e-9)
        k1 = min(grid.nz - 1, math.floor(z_top / grid.res + 1e-9))
        return {(i, j, k) for i in range(max(0, i0), min(grid.nx - 1, i1) + 1)
                for j in range(max(0, j0), min(grid.ny - 1, j1) + 1) for k in range(0, k1 + 1)}
    obstacles, timed = set(), []
    for o in world.get("inspection_objects", []) + world.get("buildings", []):
        dx, dy = o.get("size_m", (0.0, 0.0))
        obstacles |= cells_in(o["x"] - dx / 2, o["x"] + dx / 2, o["y"] - dy / 2, o["y"] + dy / 2, o["height_m"])
    for z in world.get("no_fly_zones", []):
        cells = cells_in(z["x_min"], z["x_max"], z["y_min"], z["y_max"], HALL["zmax"])
        if z.get("closed") == "always":
            obstacles |= cells
        elif z.get("closed_until_s", 0) > 0:
            timed.append({"name": z["name"], "cells": cells, "from": 0, "to": math.ceil(z["closed_until_s"] / dt)})
    return obstacles, timed


# ---------------------------------------------------------------- 2  schedule: start time of every leg
def absolute(path, t0):
    """Path with index = time step. 4DPlanning writes paths in absolute time: an agent with start time
    t0 > 0 gets t0-1 extra copies of its start cell in front (found 20 Nov 2026 in Webots: reading them as
    relative made every later leg wait twice). A relative path (straight fallback) is padded the same way."""
    lead = next((i for i, c in enumerate(path) if c != path[0]), len(path))
    if t0 >= 2 and lead >= t0 - 1:
        return [path[0]] + path                    # planner file: index i is time i+1
    return [path[0]] * t0 + path



def schedule(program, legs, paths, delay):
    """Walk the task lists in time. A leg starts when the previous task of the same drone is done,
    all its 'after' tasks are done, and its extra delay (from repairs) has passed.
    Returns task end times and the start step of every leg. Fixed-point loop for 'after'."""
    end, begin = {}, {}
    for _ in range(50):
        changed = False
        for u, prog in program.items():
            t = 0
            for it in prog["tasks"]:
                ready = max([t] + [end.get(a, math.inf) for a in it["after"]])
                if math.isinf(ready):
                    break                                   # waits for a task not yet timed
                if "leg" in it:
                    k = it["leg"]
                    # a delayed first leg is waited for on the ground (later takeoff), not in the air
                    start = ready + (0 if k == prog.get("first_leg") else delay.get(k, 0))
                    legs[k]["t0"] = start
                    t = max(start, len(absolute(paths[k], start)) - 1)
                else:
                    if it["action"] == "takeoff":
                        ready += delay.get(prog.get("first_leg"), 0)
                    begin[it["id"]] = ready
                    t = ready + it.get("hold", 0)
                if end.get(it["id"]) != t:
                    end[it["id"]], changed = t, True
        if not changed:
            end["_begin"] = begin
            return end
    raise RuntimeError("schedule does not settle (circular 'after'?)")


# ---------------------------------------------------------------- 3  path generation
def straight_path(a, b):
    """Fallback without 4DPlanning: axis steps that follow the straight line (one cube per step)."""
    path, cur = [a], list(a)
    while tuple(cur) != b:
        d = [b[i] - cur[i] for i in range(3)]
        i = max(range(3), key=lambda j: abs(d[j]))
        cur[i] += 1 if d[i] > 0 else -1
        path.append(tuple(cur))
    return path


def map_text(grid, obstacles, timed):
    """4DPlanning map: size; obstacles (one cell per line); no-fly zones ('id t_start t_end n', then n cells),
    active for t_start <= t < t_end in planner steps."""
    lines = [f"{grid.nx} {grid.ny} {grid.nz}", str(len(obstacles))]
    lines += [f"{i} {j} {k}" for i, j, k in sorted(obstacles)]
    lines.append(str(len(timed)))
    for n, z in enumerate(timed):
        lines.append(f"{n} {z['from']} {z['to']} {len(z['cells'])}")
        lines += [f"{i} {j} {k}" for i, j, k in sorted(z["cells"])]
    return "\n".join(lines) + "\n"


def run_4dplanning(exe, legs, grid, workdir, cutoff, hall_map=None):
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "hall.3dmap").write_text(hall_map or f"{grid.nx} {grid.ny} {grid.nz}\n0\n0\n")
    lines = [f"{grid.nx} {grid.ny} {grid.nz}", str(len(legs))]
    for g in legs:
        lines.append(" ".join(map(str, (*g["start"], *g["goal"], g["t0"], PLAN_RADIUS, 1, 0))))
    (workdir / "legs.3dscen").write_text("\n".join(lines) + "\n")
    cmd = [str(exe), "-m", str(workdir / "hall.3dmap"), "-a", str(workdir / "legs.3dscen"),
           "-k", str(len(legs)), "-t", str(cutoff), "--roundTrip", "0", "--screen", "0",
           "-o", str(workdir / "result"), "--outputPaths", str(workdir / "paths")]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=cutoff + 30)
    if r.returncode != 0 or not (workdir / "paths").exists():
        raise RuntimeError(f"4DPlanning failed (exit {r.returncode}): {r.stderr[-300:]}")
    paths = {}
    for line in (workdir / "paths").read_text().splitlines():
        m = re.match(r"Agent (\d+) \[[^\]]*\][^:]*:(.*)", line.strip())
        if m:
            paths[int(m.group(1))] = [tuple(map(int, c)) for c in
                                      re.findall(r"\((-?\d+),(-?\d+),(-?\d+)\)", m.group(2))]
    if len(paths) != len(legs):
        raise RuntimeError(f"4DPlanning returned {len(paths)} paths for {len(legs)} legs")
    return [paths[i] for i in range(len(legs))]


# ---------------------------------------------------------------- 4  independent verification
def timelines(program, legs, paths, end):
    """Cell of every drone at every time step, from takeoff until landing (None = on the ground)."""
    tl = {}
    for u, prog in program.items():
        cells, here, t = {}, prog["home"], 0
        for it in prog["tasks"]:
            if "leg" in it:
                g = legs[it["leg"]]
                ap = absolute(paths[it["leg"]], g["t0"])   # index = time; before t0 it is the start cell
                for s in range(t, len(ap)):
                    cells[s] = ap[s]
                here = ap[-1]
            else:
                # before takeoff the drone is on the ground (not in the timeline);
                # it then hovers through every waiting time until it lands
                first = end["_begin"][it["id"]] if it["action"] == "takeoff" else t
                for s in range(first, end[it["id"]] + 1):
                    cells[s] = here
            t = end[it["id"]]
        tl[u] = cells
    return tl


def verify_airspace(tl, obstacles, timed):
    """Every drone, every step: not in an obstacle, not in a zone while it is closed.
    Returns (time, drone, what, steps until the zone opens) for every violation."""
    out = []
    for u, cells in tl.items():
        for t, c in cells.items():
            if c in obstacles:
                out.append((t, u, "obstacle or permanently closed zone", None))
            for z in timed:
                if z["from"] <= t < z["to"] and c in z["cells"]:
                    out.append((t, u, f"zone {z['name']} (closed until step {z['to']})", z["to"] - t))
    return sorted(out, key=lambda b: (b[0], b[1]))


def verify(tl, min_cubes):
    """All pairs of drones, all time steps: Euclidean distance between cube centres >= min_cubes."""
    worst, conflicts = (math.inf, None, None), []
    for a, b in itertools.combinations(sorted(tl), 2):
        for t in sorted(set(tl[a]) & set(tl[b])):
            d = math.dist(tl[a][t], tl[b][t])
            if d < worst[0]:
                worst = (d, t, (a, b))
            if d < min_cubes:
                conflicts.append((t, a, b, d))
    return conflicts, worst


GRID_TOLERANCE_PCT = 0.5   # grid (10 cm) and time-step (0.4 s) rounding; the 20 % reserve itself is the safety margin


def battery_after(world, tl, dt, grid):
    """World 2: battery at landing for the FINAL plan: the distance the drone will really fly (its waypoints)
    plus all hovering, including waiting the compiler added (the validators' estimate cannot know it).
    Text if a drone would land below the reserve, else None."""
    lim = world.get("limits", {})
    if "battery_use" not in lim:
        return None
    use = lim["battery_use"]
    uas = {u["id"]: u for u in world["uas"]}
    for u, cells in tl.items():
        ts = sorted(cells)
        wps = compress(cells, grid, dt)
        pts = [(p["x"], p["y"], p["z"]) for p in wps]
        dist = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        still = sum(1 for a, b in zip(ts, ts[1:]) if cells[a] == cells[b])    # steps standing still in the air
        hover_s = max(0.0, still * dt - TAKEOFF_S - LAND_S)
        left = uas[u]["battery_pct"] - (use["takeoff_land_pct"] + use["per_m_pct"] * dist + use["per_hover_s_pct"] * hover_s)
        if left < lim["reserve_pct"] - GRID_TOLERANCE_PCT:
            return (f"{u} would land with about {left:.0f}% battery after {dist:.1f} m and {hover_s:.0f} s of hovering "
                    f"in this plan (reserve {lim['reserve_pct']}%)")
    return None


def camera_points(program, end, dt):
    """Planned camera positions with their hover window [s], per drone (empty for World 1)."""
    out = {}
    for u, prog in program.items():
        for it in prog["tasks"]:
            if it["action"] == "camera":
                out.setdefault(u, []).append({**it["camera"], "t_from": round(end["_begin"][it["id"]] * dt, 2),
                                              "t_to": round(end[it["id"]] * dt, 2)})
    return out


def moving_leg(program, legs, paths, u, t):
    """The leg drone u is flying at time t, or None if it is hovering (service, camera, waiting)."""
    for it in program[u]["tasks"]:
        if "leg" in it:
            k = it["leg"]
            t0 = legs[k].get("t0", 0)
            if t0 <= t < len(absolute(paths[k], t0)) - 1:
                return k
    return None


def leg_at(program, legs, u, t):
    """The leg of drone u that is active at (or the last one before) time t, for the repair."""
    best = None
    for it in program[u]["tasks"]:
        if "leg" in it and legs[it["leg"]]["t0"] <= t:
            best = it["leg"]
    if best is None:
        best = next(it["leg"] for it in program[u]["tasks"] if "leg" in it)
    return best


# ---------------------------------------------------------------- 5  output
def compress(tl_u, grid, dt, tol=0.75):
    """Timed waypoints in metres. The planner moves one cube per step, so diagonal flight becomes a
    staircase of many tiny moves. We simplify in space-time (x, y, z, t*speed) with Ramer-Douglas-Peucker:
    a point is dropped when the straight, constant-speed segment passes within tol cubes of it.
    Waiting stays exact, because time is one of the four coordinates."""
    ts = sorted(tl_u)
    pts = [(*tl_u[t], float(t)) for t in ts]           # 4D: cubes and steps (1 step = 1 cube at cruise speed)

    def rdp(lo, hi):
        if hi - lo < 2:
            return [lo, hi]
        a, b = pts[lo], pts[hi]
        seg = [q - p for p, q in zip(a, b)]
        L2 = sum(v * v for v in seg) or 1e-9
        best, idx = -1.0, None
        for i in range(lo + 1, hi):
            w = [q - p for p, q in zip(a, pts[i])]
            f = max(0.0, min(1.0, sum(x * y for x, y in zip(w, seg)) / L2))
            d = math.dist(pts[i], [p + f * v for p, v in zip(a, seg)])
            if d > best:
                best, idx = d, i
        if best <= tol:
            return [lo, hi]
        return rdp(lo, idx)[:-1] + rdp(idx, hi)

    keep = rdp(0, len(pts) - 1)
    return [{"t": round(ts[i] * dt, 2), **dict(zip("xyz", grid.metres(tl_u[ts[i]])))} for i in keep]


def flown_distance(trajectories):
    """Closest distance between two drones on the paths they really fly: the compressed waypoints, straight
    between them at constant speed, only while both are in the air (between their first and last waypoints; takeoff
    and landing are vertical below them, as in verify(), which also compares common time steps only). verify() checks
    the cube timelines at whole time steps; compress() may move a path by up to tol cubes, and two drones can come
    closer between two steps. Exact per interval (relative motion is linear there).
    Returns (distance m, time s, (drone a, drone b)), or (None, None, None) for one drone."""
    def at(wps, t):
        if t <= wps[0]["t"]:
            return [wps[0][k] for k in "xyz"]
        for p, q in zip(wps, wps[1:]):
            if t <= q["t"]:
                f = (t - p["t"]) / ((q["t"] - p["t"]) or 1e-9)
                return [p[k] + f * (q[k] - p[k]) for k in "xyz"]
        return [wps[-1][k] for k in "xyz"]

    best = (math.inf, None, None)
    for a, b in itertools.combinations(sorted(trajectories), 2):
        wa, wb = trajectories[a], trajectories[b]
        lo, hi = max(wa[0]["t"], wb[0]["t"]), min(wa[-1]["t"], wb[-1]["t"])
        if lo > hi:                                       # never in the air at the same time
            continue
        ts = sorted({lo, hi} | {w["t"] for w in wa + wb if lo <= w["t"] <= hi})
        for t0, t1 in zip(ts, ts[1:]):
            r0 = [p - q for p, q in zip(at(wa, t0), at(wb, t0))]
            r1 = [p - q for p, q in zip(at(wa, t1), at(wb, t1))]
            v = [y - x for x, y in zip(r0, r1)]
            vv = sum(x * x for x in v)
            s = 0.0 if vv < 1e-12 else max(0.0, min(1.0, -sum(x * y for x, y in zip(r0, v)) / vv))
            d = math.dist([0, 0, 0], [x + s * y for x, y in zip(r0, v)])
            if d < best[0]:
                best = (d, t0 + s * (t1 - t0), (a, b))
        if len(ts) == 1:
            d = math.dist(at(wa, ts[0]), at(wb, ts[0]))
            if d < best[0]:
                best = (d, ts[0], (a, b))
    return (None, None, None) if best[1] is None else (round(best[0], 3), round(best[1], 2), best[2])


def plot(result, out_png, world):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("  (no plot: sudo apt install -y python3-matplotlib)")
        return
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4.5))
    for p in world["places"]:
        a.plot(p["x"], p["y"], "s", color="0.6", markersize=9)
        a.annotate(p["name"], (p["x"], p["y"]), textcoords="offset points", xytext=(6, 6), fontsize=8)
    for z in world.get("no_fly_zones", []):
        a.add_patch(plt.Rectangle((z["x_min"], z["y_min"]), z["x_max"] - z["x_min"], z["y_max"] - z["y_min"],
                                  color="red", alpha=0.15 if z.get("closed") == "always" else 0.08))
        a.annotate(z["name"], (z["x_min"], z["y_min"]), fontsize=7, color="red")
    for bld in world.get("buildings", []):
        dx, dy = bld["size_m"]
        a.add_patch(plt.Rectangle((bld["x"] - dx / 2, bld["y"] - dy / 2), dx, dy, color="0.45", alpha=0.6))
        a.annotate(f"{bld['name']} {bld['height_m']} m", (bld["x"], bld["y"]), fontsize=7, ha="center")
    for o in world.get("inspection_objects", []):
        a.plot(o["x"], o["y"], "^", color="0.3", markersize=8)
        a.annotate(o["name"], (o["x"], o["y"]), textcoords="offset points", xytext=(6, -10), fontsize=8)
    for u, wps in result["trajectories"].items():
        line, = a.plot([w["x"] for w in wps], [w["y"] for w in wps], ".-", label=u)
        b.plot([w["t"] for w in wps], [w["x"] for w in wps], "-", color=line.get_color(), label=f"{u} x")
    a.set_title("Planned paths, top view"); a.axis("equal"); a.grid(True); a.legend(fontsize=8)
    a.set_xlabel("x [m]"); a.set_ylabel("y [m]")
    b.set_title("x position over time"); b.set_xlabel("t [s]"); b.set_ylabel("x [m]"); b.grid(True)
    fig.tight_layout(); fig.savefig(out_png, dpi=150)
    print(f"  plot: {out_png}")


# ---------------------------------------------------------------- main loop
def compile4d(mission, world, planner="straight", sep=0.4, res=RES, max_repairs=20, delay_steps=3,
              workdir=Path("plan4d_work"), cutoff=10):
    grid = Grid(res)
    dt = res / CRUISE_SPEED
    steps = {"dt": dt, "takeoff": round(TAKEOFF_S / dt), "service": round(SERVICE_S / dt),
             "land": round(LAND_S / dt)}
    program, legs = build_program(mission, world, grid, steps)
    if not legs:
        raise ValueError("mission has no goto legs")
    obstacles, timed = airspace(world, grid, dt)
    hall_map = map_text(grid, obstacles, timed)
    min_cubes = sep / res
    delay, history, tries = {}, [], {}
    paths = [straight_path(g["start"], g["goal"]) for g in legs]      # first estimate of durations
    t_start = time.time()
    for it in range(max_repairs + 1):
        # start times depend on path lengths and path lengths on start times: settle both
        for _ in range(5):
            end = schedule(program, legs, paths, delay)
            if planner == "straight":
                new = [straight_path(g["start"], g["goal"]) for g in legs]
            else:
                new = run_4dplanning(Path(planner).expanduser(), legs, grid, workdir, cutoff, hall_map)
            if new == paths:
                break
            paths = new
        end = schedule(program, legs, paths, delay)
        tl = timelines(program, legs, paths, end)
        conflicts, worst = verify(tl, min_cubes)
        blocked = verify_airspace(tl, obstacles, timed)
        history.append({"iteration": it, "conflict_steps": len(conflicts), "airspace_steps": len(blocked),
                        "min_distance_m": None if worst[1] is None else round(worst[0] * res, 3)})
        permanent = [b for b in blocked if b[3] is None]
        if permanent:                       # waiting cannot help: the path itself goes through it
            t, u, what, _ = permanent[0]
            return {"status": "REFUSED", "reason": f"{u}'s path enters an {what} at t = {t * dt:.1f} s",
                    "min_sep_m": sep, "history": history, "planning_time_s": round(time.time() - t_start, 3)}
        if not conflicts and not blocked:
            low = battery_after(world, tl, dt, grid)
            if low:
                return {"status": "REFUSED", "reason": low, "min_sep_m": sep, "history": history,
                        "planning_time_s": round(time.time() - t_start, 3)}
            alone = worst[1] is None                          # one drone only: no distance to report
            trajectories = {u: compress(tl[u], grid, dt) for u in tl}
            flown = flown_distance(trajectories)              # reported, not (yet) a reason to refuse
            return {"status": "OK", "dt_s": dt, "res_m": res, "min_sep_m": sep,
                    "min_distance_m": None if alone else round(worst[0] * res, 3), "closest_pair": worst[2],
                    "closest_at_s": None if alone else round(worst[1] * dt, 2), "repairs": it,
                    "planning_time_s": round(time.time() - t_start, 3),
                    "delays_steps": {legs[k]["task"]: v for k, v in delay.items()},
                    "history": history,
                    "flown_min_distance_m": flown[0], "flown_closest_at_s": flown[1], "flown_closest_pair": flown[2],
                    "trajectories": trajectories,
                    "camera_points": camera_points(program, end, dt)}
        # repair the first problem in time
        if blocked and (not conflicts or blocked[0][0] <= min(conflicts)[0]):
            # closed zone: the leg that flies into it starts when the zone opens (one repair, not many small ones)
            t, u, _, wait = blocked[0]
            k = moving_leg(program, legs, paths, u, t)
            k = leg_at(program, legs, u, t) if k is None else k
            delay[k] = delay.get(k, 0) + max(delay_steps, wait)
            continue
        # two drones too close: delay the one that is flying into the other; if both fly, the later one
        t, a, b, _ = min(conflicts)
        ma, mb = moving_leg(program, legs, paths, a, t), moving_leg(program, legs, paths, b, t)
        if (ma is None) != (mb is None):
            k = ma if mb is None else mb
        else:
            la, lb = leg_at(program, legs, a, t), leg_at(program, legs, b, t)
            k = la if (legs[la]["t0"], a) > (legs[lb]["t0"], b) else lb
        step = delay_steps
        pair = tuple(sorted((a, b)))
        tries[pair] = tries.get(pair, 0) + 1
        if tries[pair] > 3:
            # the same two drones keep meeting (e.g. one corridor in opposite directions): the drone being
            # repaired gives way and starts this leg only after the other drone has landed
            other = b if legs[k]["uas"] == a else a
            landed = end[program[other]["tasks"][-1]["id"]]
            step = max(delay_steps, landed - legs[k]["t0"] + 1)
        delay[k] = delay.get(k, 0) + step
    return {"status": "REFUSED", "reason": f"no conflict-free plan after {max_repairs} repairs",
            "min_sep_m": sep, "history": history,
            "planning_time_s": round(time.time() - t_start, 3)}


def compile_return(plan, world, planner="straight", sep=0.4, workdir=Path("plan4d_work_return")):
    """Second plan after a mission: every drone that landed away from its start position flies back and lands there.
    Built as an ordinary mission (takeoff, goto, land) from where the drones landed, so it is planned, checked and
    repaired like any other; giving way happens on the ground. Returns None if every drone is already home."""
    w = json.loads(json.dumps(world))
    uas = {u["id"]: u for u in w["uas"]}
    tasks = []
    for u, wps in plan["trajectories"].items():
        home = uas[u].get("home", uas[u]["position"])
        end = wps[-1]
        if math.dist((end["x"], end["y"]), (home["x"], home["y"])) <= RES:
            continue
        uas[u]["home"] = dict(home)
        uas[u]["position"] = dict(uas[u]["position"], x=end["x"], y=end["y"])
        w["places"].append({"name": f"start of {u}", "x": home["x"], "y": home["y"]})
        n = len(tasks)
        tasks += [{"id": f"r{n + 1}", "uas": u, "action": "takeoff"},
                  {"id": f"r{n + 2}", "uas": u, "action": "goto", "target": f"start of {u}"},
                  {"id": f"r{n + 3}", "uas": u, "action": "land"}]
    if not tasks:
        return None
    return compile4d({"mission_id": "return", "tasks": tasks}, w, planner, sep, workdir=workdir)


def main():
    ap = argparse.ArgumentParser(description="Mission JSON -> verified 4D trajectories (Task 5).")
    ap.add_argument("mission")
    ap.add_argument("--world", default=str(WORLD))
    ap.add_argument("--planner", default="straight", help="path to preflight_plan, or 'straight'")
    ap.add_argument("--sep", type=float, default=0.4, help="minimum distance between drones [m]")
    ap.add_argument("--res", type=float, default=RES, help="cube size [m]")
    ap.add_argument("--max-repairs", type=int, default=20)
    ap.add_argument("--out", default="plan4d_out")
    ap.add_argument("--plot", action="store_true")
    ap.add_argument("--return-home", action="store_true",
                    help="also plan the way back: trajectories_return.json flies every drone back to its start")
    args = ap.parse_args()
    mission = json.loads(Path(args.mission).read_text())
    world = json.loads(Path(args.world).read_text())
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    print(f"Mission {mission.get('mission_id')}: {len(mission.get('tasks', []))} tasks, planner = {args.planner}")
    if not mission.get("tasks"):
        print("NOTHING TO COMPILE: the mission is a refusal (empty task list).")
        return 1
    try:
        res = compile4d(mission, world, args.planner, args.sep, args.res, args.max_repairs,
                        workdir=out / "work")
    except (ValueError, RuntimeError) as e:      # e.g. no goto legs, point outside the hall, 4DPlanning failed
        res = {"status": "REFUSED", "reason": f"compiler error: {e}", "min_sep_m": args.sep, "history": []}
    for h in res["history"]:
        print(f"  iteration {h['iteration']}: {h['conflict_steps']} conflict steps, "
              f"{h.get('airspace_steps', 0)} steps in closed airspace, closest {h['min_distance_m']} m")
    (out / "trajectories.json").write_text(json.dumps(res, indent=2))
    if res["status"] != "OK":
        print(f"REFUSED: {res['reason']} (fail closed, nothing is flown)")
        return 1
    if res["closest_pair"]:
        print(f"OK after {res['repairs']} repairs: closest {res['min_distance_m']} m "
              f"({res['closest_pair'][0]}-{res['closest_pair'][1]} at {res['closest_at_s']} s), "
              f"required {res['min_sep_m']} m, planning time {res['planning_time_s']} s")
        fd = res.get("flown_min_distance_m")
        if fd is not None:
            print(f"  on the flown paths (waypoints, continuous): closest {fd} m at {res['flown_closest_at_s']} s"
                  + (f"  WARNING: below the required {res['min_sep_m']} m" if fd < res["min_sep_m"] else ""))
    else:
        print(f"OK: one drone only, planning time {res['planning_time_s']} s")
    for u, cps in res.get("camera_points", {}).items():
        print(f"  {u}: {len(cps)} camera positions ({cps[0]['object']}), {cps[0]['t_from']} s -> {cps[-1]['t_to']} s")
    if res["delays_steps"]:
        print(f"  delays added: { {k: f'{v * res['dt_s']:.1f} s' for k, v in res['delays_steps'].items()} }")
    for u, w in res["trajectories"].items():
        print(f"  {u}: {len(w)} waypoints, {w[0]['t']} s -> {w[-1]['t']} s")
    print(f"  written: {out / 'trajectories.json'}")
    if args.return_home:
        back = compile_return(res, world, args.planner, args.sep, workdir=out / "work_return")
        if back is None:
            print("  way back: every drone ends at its start position")
        else:
            (out / "trajectories_return.json").write_text(json.dumps(back, indent=2))
            print(f"  way back: {back['status']}" + (f" ({back['reason']})" if back["status"] != "OK" else
                  f", {max(w[-1]['t'] for w in back['trajectories'].values())} s") + f"  ->  {out / 'trajectories_return.json'}")
    if args.plot:
        plot(res, out / "trajectories.png", world)
    return 0


if __name__ == "__main__":
    sys.exit(main())
