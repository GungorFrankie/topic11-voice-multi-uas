# Task 5 · Mission compiler with 4D trajectories

Goal (topic sheet): parse the Mission JSON, turn each UAS's tasks into collision-free 4D trajectories with
[4DPlanning](https://github.com/amathsow/4DPlanning) (Sow et al., AAMAS 2026), and verify them in Webots.

We did this in two phases:
- **Phase A:** [`pipeline/fly_mission.py`](../pipeline/fly_mission.py) separates the drones by altitude layers.
  It is simple and safe, but it does not scale to eight drones in a 1.5 m high hall.
- **Phase B (this folder):** replaces the layers with planned 4D paths. First version since 20 Nov 2026.

| File | What it does |
|---|---|
| `planner4d.py` | Mission JSON → one planner agent per `goto` leg → 4DPlanning → own separation check → delay repair → timed waypoints, or REFUSED |
| `fly_4d.py` | Flies `trajectories.json` in Webots with a common start time on the simulation clock; logs the real minimum distance and the tracking error |
| `check_paths.py` | Separation check for a 4DPlanning path file, independent of the planner |
| `cross_test_mission.json` | Test mission: two drones whose legs cross at the same time |

## Usage

```bash
cd task5_compiler
python3 planner4d.py cross_test_mission.json --planner ~/4DPlanning/preflight_plan --sep 0.4 --plot
python3 planner4d.py cross_test_mission.json --planner straight     # without 4DPlanning: straight legs
python3 fly_4d.py plan4d_out/trajectories.json --dry-run            # print the command schedule only
python3 fly_4d.py plan4d_out/trajectories.json                      # fly (simulator READY, drones at start)
python3 check_paths.py PATHS_FILE                                   # check a raw 4DPlanning path file
```

`pipeline/run_pipeline.py` calls the same functions for the whole chain (default `--sep 0.4`). 4DPlanning
is built by `scripts/install_4dplanning.sh` (see [SETUP.md](../SETUP.md), step 6).

## How the compiler works

1. **Grid:** the hall x, y ∈ [−2, 2] m, z ∈ [0, 1.5] m in 0.1 m cubes (41 × 41 × 16 cells).
   At the cruise speed of 0.25 m/s one cube takes one time step, Δt = 0.4 s.
2. **Legs:** every `goto` becomes one planner agent (one start cell, one goal cell, a start time). Takeoff, pickup,
   dropoff and landing take 3 s each; `hold` adds its duration. `after` delays a drone until the named tasks are done.
3. **Planning:** writes a `.3dmap` and a `.3dscen` file, runs
   `preflight_plan -m … -a … -k N -t 10 --roundTrip 0 --screen 0`, and reads the cell paths back.
4. **Own separation check:** goes through the full timeline of every drone, including hovering and waiting,
   and finds all time steps where two drones are closer than `--sep` (default 0.3 m in `planner4d.py`).
5. **Repair:** delays the leg of the drone that started later by 3 steps (1.2 s) and plans again. After 20
   repairs without a conflict-free plan, the mission is REFUSED (fail closed).
6. **Output:** the cell paths are simplified to the waypoints where the direction changes or a wait starts,
   then converted to metres and seconds in `trajectories.json`.

4DPlanning in short: C++17 (Boost, Eigen). Input is a voxel map and a scenario with start cell, goal cell, start
time, radius and speed per agent. Output is one cell per time step; a repeated cell means waiting. The method is
prioritised planning followed by large neighbourhood search to repair conflicts.

## World v2: inspections, obstacles and no-fly zones (5 Dec 2026)

For `pipeline/world_v2.json` the compiler does three more things. World v1 has none of these fields and is
compiled exactly as before (checked: identical trajectories for `cross_test_mission.json` and
`v2_two_deliveries_then.json`).

- **`inspect`** becomes one leg per camera position of the object's standard pattern, each followed by a hover of
  the object's dwell time. The plan lists every camera position with its hover window (`camera_points`), and
  `fly_4d.py` reports after the flight how many were reached (within 0.15 m during the window).
- **Airspace:** inspection objects (`size_m`, `height_m`) and zones closed at all times are written as obstacles;
  the helipad area, closed until t = 60 s, is written as a 4DPlanning no-fly zone with that time window. The own
  check also tests every cell of every drone against both. A path through an obstacle is refused; a path into a
  zone that is still closed is delayed until the zone opens.
- **Final battery check:** waiting that the compiler adds in the air costs battery the validators could not know.
  After planning, the battery at landing is recomputed for the final timeline; below the reserve, the plan is refused.

**Return to start (6 Dec 2026):** with `return_to_start` in the world, every drone gets a return leg to its start
position before it lands. The final battery check uses the distance of the waypoints actually flown and the time
standing still (tolerance 0.5 percentage points for grid and time-step rounding).

Two changes to the repair, needed because straight legs can share a corridor in opposite directions:

- the drone that flies *into* the conflict is delayed (before: the one whose leg started later, even if it was
  hovering at a depot);
- if the same two drones still meet after three small delays, the one being repaired waits until the other has
  landed; a delayed first leg is waited for on the ground (later takeoff), not hovering.

Checked without 4DPlanning (straight-line fallback): all 41 possible requests of the world v2 test set, built as
ideal missions, compile; two plans (`water_tank` inspection; delivery + `antenna_mast` inspection) were flown against
the simulator stand-in with 8/8 camera positions reached each.

First run with 4DPlanning and Webots (5 Dec 2026), `examples_v2/valid/v2_inspection.json` (cf235 inspects the water
tank): 4DPlanning accepted the map with obstacles and the time-limited zone and planned in 0.16 s without conflicts.
In Webots: **8/8 camera positions reached** (within 0.15 m during the planned hover), tracking error 0.09 m mean /
0.38 m max, at most 0.48 s behind the plan; 37.6 s of simulated flight took 634 s of real time. Plan:
[figures/task5_v2_water_tank_inspection_plan.png](../figures/task5_v2_water_tank_inspection_plan.png).
Not yet flown in Webots: several drones at once in world v2, and a route past a closed zone.

```bash
python3 planner4d.py ../pipeline/examples_v2/valid/v3_delivery_and_inspection.json \
    --world ../pipeline/world_v2.json --planner ~/4DPlanning/preflight_plan --sep 0.4 --plot
python3 fly_4d.py plan4d_out/trajectories.json
```

## Findings about 4DPlanning

1. **"0 colliding pairs", but a conflict in the path file.** With two crossing agents, both starting at time 0,
   the planner reported no collisions while its path file put both drones in the same cube at the same time. The
   authors' own `simulate_paths` confirmed this. The compiler therefore uses the planner only to generate paths
   and decides itself whether they are safe.
2. **Paths are in absolute time.** An agent with start time t0 gets t0 − 1 copies of its start cell in front.
   Read as relative paths, every later leg waited twice: cf233 waited 10.8 s instead of 3.2 s at the depot.
   Safety was not affected, because the flight followed the timeline we had checked; only time was lost.
   Fixed in `absolute()`.

## Results (20 Nov 2026)

Planning only, `cross_test_mission.json`, real 4DPlanning:

| Required distance | Repairs | Delay added | Closest distance | Planning time |
|---|---|---|---|---|
| 0.3 m | 1 | 1.2 s | 0.32 m (first plan: 0.0 m) | 0.17 s |
| 0.5 m | 2 | 2.4 s | 0.60 m | – |

Flight in Webots, `cross_test_mission.json`, `--sep 0.4`: flown as planned. The real minimum distance was 0.71 m
(planned 0.60 m), the tracking error 0.09 m mean / 0.41 m max, and no drone fell behind the plan. 51 s of
simulated flight took 767 s of real time (real-time factor about 0.07, software rendering under WSL).

A whole-chain run (request → LLM → validators → compiler → flight) is summarised in the main
[README](../README.md#preliminary-results).

## Limits and open questions

- Drones are treated as spheres; downwash (air pushed down by a drone above) is not modelled.
- One agent per leg means a drone's legs are planned as separate agents. The compiler joins them into one timeline
  and checks the joined timeline, but the planner itself does not see the whole route of a drone.
- The planner's `radius` units are not documented; we pass 1 cube and rely on our own check.
- Voxel size and time step are our choice for the hall, not taken from the paper; to be discussed with the supervisor.
- So far only world v1 missions with two drones have been flown with the 4D compiler in Webots.
