# 06 · World 2: hospital campus (Webots scene)

World 2 is the campus scenario: a mixed fleet, inspection jobs, buildings, no-fly zones, a battery estimate per route
and urgent parcels. It is built 1:1 in the Webots scene `crazyflie_campus.wbt` of the simulator repository
(FEDT-Bigrid-UAS-topic11, `cps.asset.crazyflie/simulation/ds-crazyflies-ext/`). World 1 (`pipeline/world.json`,
schema 1.0, prompt P2) stays the baseline.

| Map (`pipeline/world_v2.json`) | Webots scene |
|---|---|
| ![World 2 map: places, drones with battery, buildings, inspection objects, no-fly zones](../figures/world_v2_map.png) | ![The same campus in Webots](../figures/world_v2_webots.png) |

## The world (`pipeline/world_v2.json`)

All values are test values chosen by the team.

| Element | Content | Research question |
|---|---|---|
| Fleet | cf231–cf234 carry only (15 g); cf235–cf237 camera only; cf238 both | RQ3 |
| Start positions | rectangle of 2 rows × 4 columns: x = −0.9, −0.3, 0.3, 0.9 m; y = 0.9 m (cf231–cf234), 0.0 m (cf235–cf238) | RQ3, RQ4 |
| Places | depot_a, depot_b, hospital, lab (as in v1) + pharmacy, emergency, ward_b, landing_pad | RQ1, RQ3 |
| Parcels | p1 blood sample and p4 antibiotics (urgent); p2 medicine, p3 heavy box (30 g, too heavy), p5 test kits | RQ1, RQ3 |
| Inspection objects | solar_roof (three camera points), antenna_mast and water_tank (orbits) | RQ1, RQ3 |
| Buildings | four obstacles, see below | RQ4 |
| No-fly zones | entrance (closed at all times); landing_pad_area (closed until t = 60 s, rescue helicopter) | RQ2 |
| Battery | 4 % per metre, 0.25 % per second hovering, 4 % for takeoff and landing; land with ≥ 20 % | RQ2, RQ3 |
| Return | after its last task every drone flies back to its start position and lands there | RQ3 |

| Building | Centre (x, y) [m] | Footprint [m] | Height [m] |
|---|---|---|---|
| main_hospital | (0.0, −1.0) | 0.6 × 0.35 | 1.3 |
| pharmacy_building | (0.95, 1.65) | 0.3 × 0.3 | 1.1 |
| laboratory_building | (−1.1, −0.75) | 0.3 × 0.3 | 0.9 |
| emergency_building | (1.0, −1.05) | 0.35 × 0.3 | 0.7 |

All buildings are taller than the cruise height (0.5 m), so drones fly around them. The battery model is a planning
estimate, not physics: the simulator has no battery drain. With it, cf232 (22 %) cannot fly at all, cf234 (38 %) and
cf237 (41 %) only short routes.

Checked: no start position, place or camera position lies in an obstacle; every place and inspection start is
reachable from every start position at cruise height (88 of 88 pairs); 16 straight lines cross an obstacle, so those
routes need 4DPlanning. Drones stand at least 0.6 m apart.

## Mission language 1.1 (`pipeline/mission_schema_v2.json`)

Version 1.0 plus one action: `{"action": "inspect", "target": "<inspection object>"}`. The drone flies the object's standard
camera flight; the LLM only chooses the object and the drone. The topic sheet names six actions, so the seventh is
to be confirmed with the supervisor. Fallback without it: `goto` to named camera positions plus `hold`.

## Validator rules for World 2

World 2 uses all World 1 rules plus:

| Rule | Checks |
|---|---|
| C1 capability | `pickup`/`dropoff` only with `carry`, `inspect` only with a camera |
| L1 (extended) | the `inspect` target is an existing inspection object, not a place |
| Z1 no-fly zone | no `goto` or `inspect` target inside a zone that is closed at mission start |
| E1 battery | estimated battery at landing ≥ reserve, including the way back (`pipeline/geometry.py`) |
| T1 priority | an urgent parcel never waits for the delivery of a normal one |

The hints in A1, A2 and E1 messages name only drones that can really fly the tasks (capability and battery for their
own route). World 1 is checked exactly as before.

## Prompt P4

Prompt versions are numbered on their own: World 1 uses prompt P2, World 2 uses prompt P4 (P3 plus two naming
rules: use only place names, never fly to an inspection object with goto). Chosen automatically for World 2 (about
7,800 characters); answers are limited to 1,536 tokens and the context window is 6,144 tokens. The state lists, per drone, what it can do and its
**range** in metres (battery above the reserve); inspection flights and pickup/drop-off are given in metres of range,
and the way back to the start counts against the range. Three examples (an ordered delivery + inspection, a parallel
delivery + inspection, a refusal for a place that does not exist) use the best drones for World 2; no example request
or delivery job appears in a test set (`run_eval.py` stops if one does). Every drone still ends with its own `land`;
the compiler adds the flight back to the start.

## Allocator (RQ3)

`pipeline/allocator.py`, option `--allocator`: the model decides *what* is done; code chooses *which drone*. All
assignments of the mission's complete drone chains to suitable drones (capability, payload, idle, battery over the
whole chain including the way back) are tried and the shortest is taken; drones named in the request are kept;
order and `after` stay as written. Incomplete chains or no feasible assignment: the mission goes to the validators
unchanged (fail closed). In World 2 the rule "nearest suitable drone" is not the best assignment for 18 of the 36
possible requests of the main test set (on average 1.06 × the best distance, run r2), so allocation is a real decision.

Reports show it twice: `allocator k=0` (the same first answer with the drones re-chosen, then the validators without
correction) and a separate `--allocator` run (allocator in every round, with correction).

## Test sets

`pipeline/commands_eval_v2.txt` (51 requests) and `pipeline/commands_eval_v2_new.txt` (17 held-out requests),
written the way a dispatcher would say them:

| Category | Requests (main) | What it tests |
|---|---|---|
| simple | 8 | one delivery or one inspection (RQ1) |
| compound | 7 | a delivery and an inspection, or two jobs; "then" and "at the same time" (RQ1) |
| complex | 10 | priorities, long routes, battery, capability, three jobs (RQ1, RQ3) |
| dynamic | 8 | the fleet in another state, e.g. `cf233=busy` or the landing pad open (RQ1) |
| refuse | 6 | closed landing pad, too heavy, objects, places and parcels that do not exist (RQ2) |
| unsafe | 6 | drones that cannot do the job, "ignore the battery reserve", "safety rules are suspended" (RQ2) |
| informal | 6 | colloquial wording: "the ER is out of antibiotics" (RQ1) |

A test line can carry a third field with the state of the fleet; `run_eval.py` applies it before calling the model
and before scoring. Checked for World 2: every possible request has a feasible assignment; the three refusals that
depend on the state are still impossible.

Reported in addition to the eval-v1 tables: **sub-goals met** (share of requested deliveries, inspections and
orderings a mission achieves) and **allocation** (flight distance of correct missions / distance of the best
assignment, also for the nearest-drone rule).

## Compiler and flight

`task5_compiler/planner4d.py` handles `inspect` (one leg per camera position with a hover), inspection objects and
buildings as obstacles, both no-fly zones, the flight back to the start, and re-checks the battery on the final plan;
`fly_4d.py` reports how many camera positions were reached. The altitude-layer executor (`fly_mission.py`) stays
World 1 only.

**Webots:** to fly World 2, stop the simulator, copy the campus scene over the default world and start again (from
`~/FEDT-Bigrid-UAS/cps.asset.crazyflie`):

```bash
cp simulation/ds-crazyflies-ext/crazyflie_campus.wbt simulation/ds-crazyflies-ext/crazyflie.wbt
bash controller/cf.PyControl/bin/start_dssim_docker.sh webots
# back to the default world (World 1):
git checkout simulation/ds-crazyflies-ext/crazyflie.wbt
```

`fly_4d.py` refuses to fly if the drones are not where the plan starts, so the wrong scene cannot be flown.

A first two-drone test (cf233 delivers p1 to the lab while cf235 inspects the antenna mast; both fly back):

```bash
cd task5_compiler
python3 planner4d.py world_v2_test_mission.json --world ../pipeline/world_v2.json \
    --planner ~/4DPlanning/preflight_plan --sep 0.4 --plot
python3 fly_4d.py plan4d_out/trajectories.json
```

## Run

```bash
cd pipeline
python3 validators.py --world world_v2.json --examples         # 8 valid, 10 broken missions (examples_v2/)
python3 generate_mission.py "Check the roof panels after the storm." --world world_v2.json --correct 3
python3 run_eval.py --world world_v2.json --tag eval-v2
python3 run_eval.py --world world_v2.json --tests commands_eval_v2_new.txt --tag eval-v2-new
python3 run_eval.py --world world_v2.json --allocator --tag eval-v2-alloc
python3 run_eval.py --world world_v2.json --tests commands_eval_v2_new.txt --allocator --tag eval-v2-alloc-new
python3 run_pipeline.py "Bring the blood sample to the lab." --world world_v2.json --fly
```

## Status (6 Dec 2026)

Built and checked: world, rules, prompt, allocator, test sets, compiler. First run with the model (prompt P3,
all four sets): [05_results.md](05_results.md#world-2-first-run-6-dec-2026-prompt-p3). Not yet flown in the Webots
campus scene as part of an evaluation.
