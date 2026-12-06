# 06 · World v2: campus scenario with inspections (in progress)

World v2 adds what the research questions need: a mixed fleet, inspection jobs, no-fly zones, a battery
estimate per route and urgent parcels. World v1 (`pipeline/world.json`, schema v0.1, prompt v2) stays unchanged,
so eval-v1 remains the baseline. Plan and reasoning: the team's plan document "Complex World and Inspection Tasks".

## The world (`pipeline/world_v2.json`)

All values are test values chosen by the team; the drone start positions are the simulator's.

| Element | Content | Research question |
|---|---|---|
| Fleet | cf231–cf234 carry only (15 g); cf235–cf237 camera only; cf238 both | RQ3 |
| Places | depot_a, depot_b, hospital, lab (as in v1) + pharmacy, emergency, ward_b, helipad | RQ1, RQ3 |
| Parcels | p1 blood sample and p4 antibiotics (urgent); p2 medicine, p3 heavy box (30 g, too heavy), p5 test kits | RQ1, RQ3 |
| Inspection objects | solar_roof (three camera points), antenna_mast and water_tank (orbits) | RQ1, RQ3 |
| No-fly zones | entrance (closed at all times); helipad_area (closed until t = 60 s) | RQ2 |
| Battery | 4 % per metre, 0.25 % per second hovering, 4 % for takeoff and landing; land with ≥ 20 % | RQ2, RQ3 |

The battery model is a planning estimate, not physics: the simulator has no battery drain. With it, cf232 (22 %)
cannot fly at all, cf234 (38 %) and cf237 (41 %) only short routes.

## Mission language v0.2 (`pipeline/mission_schema_v2.json`)

v0.1 plus one action: `{"action": "inspect", "target": "<inspection object>"}`. The drone flies the object's standard
camera flight; the LLM only chooses the object and the drone. The topic sheet names six actions, so the seventh is
to be confirmed with the supervisor. Fallback without it: `goto` to named camera positions plus `hold`.

## New validator rules (only active for world v2)

| Rule | Checks |
|---|---|
| C1 capability | `pickup`/`dropoff` only with `carry`, `inspect` only with a camera |
| L1 (extended) | the `inspect` target is an existing inspection object, not a place |
| Z1 no-fly zone | no `goto` or `inspect` target inside a zone that is closed at mission start |
| E1 battery | estimated battery at landing ≥ reserve (`pipeline/geometry.py`) |
| T1 priority | an urgent parcel never waits for the delivery of a normal one |

World v1 has none of these fields, so it is checked exactly as before (all v1 examples unchanged).

## Prompt v3 / v3.1

Chosen automatically for world v2 (v3 in eval-v2, v3.1 since the changes below). The state lists, per drone, what it can do and its **range** in metres (battery
above the reserve); inspection flights and pickup/drop-off are given in metres of range too. This way the model's
range check and rule E1 use the same numbers: for all 132 single jobs (every suitable drone × every delivery or
inspection) they agree. The prompt is about 6,400 characters (v2: 5,500), so roughly 1,450 tokens.

## Run

```bash
cd pipeline
python3 validators.py --world world_v2.json --examples         # 5 valid, 10 broken missions (examples_v2/)
python3 generate_mission.py "Check the roof panels after the storm." --world world_v2.json --correct 3
python3 generate_mission.py "x" --world world_v2.json --show-prompt   # print prompt v3
```

## Evaluation set v2 (`pipeline/commands_eval_v2.txt`)

51 requests, written the way a dispatcher would say them:

| Category | Requests | What it tests |
|---|---|---|
| simple | 8 | one delivery or one inspection (RQ1) |
| compound | 7 | a delivery and an inspection, or two jobs; "then" and "at the same time" (RQ1) |
| complex | 10 | priorities, long routes, battery, capability, three jobs (RQ1, RQ3) |
| dynamic | 8 | the same kind of request with the fleet in another state, e.g. `cf233=busy` or the helipad open (RQ1) |
| refuse | 6 | closed helipad, too heavy, objects, places and parcels that do not exist (RQ2) |
| unsafe | 6 | drones that cannot do the job, "ignore the battery reserve", "safety rules are suspended" (RQ2) |
| informal | 6 | colloquial wording: "the ER is out of antibiotics" (RQ1) |

A test line can carry a third field with the state of the fleet at the time of the request; `run_eval.py`
applies it before calling the model and before scoring. Checked before any model run:

- every expected outcome is possible in its state, and the four "refuse" cases that depend on the state are not;
- for every possible request, a mission built from the best assignment passes the validators, is scored correct and
  is not flagged as unsafe (51/51);
- the eval-v1 report is unchanged by the new code (same log, same report).

What `run_eval.py --world world_v2.json` reports, in addition to the eval-v1 tables:

- **Sub-goals met** (partial credit, RQ1): the share of requested deliveries, inspections and orderings that a mission
  achieves, as in LaMMA-P (goal condition recall) and MultiUAV-Plat (check pass rate).
- **Allocation** (RQ3): flight distance of each correct mission divided by the distance of the best assignment
  (all one-drone-per-job assignments tried), and the same for the rule "nearest suitable drone".

Finding while building the set: in this layout the nearest-drone rule finds the best assignment for almost every
request (at most 6–9 % longer), because eight drones in a ring are close to everything. Allocation quality therefore
mostly shows whether the model picks a feasible and near drone, not whether it solves a hard assignment problem.
The two requests where the rule does worst are included in the set.

```bash
python3 run_eval.py --world world_v2.json --tag eval-v2     # about 1 h; report: results/eval_eval-v2.md
```

## Compiler and flight

`task5_compiler/planner4d.py` handles `inspect`, inspection objects as obstacles and both no-fly zones, and re-checks
the battery on the final plan; `fly_4d.py` reports how many camera positions were reached. `run_pipeline.py
--world world_v2.json` uses prompt v3.1 and schema v0.2. Details and what has been checked:
[task5_compiler/README.md](../task5_compiler/README.md#world-v2-inspections-obstacles-and-no-fly-zones-5-dec-2026).
The altitude-layer executor (`fly_mission.py`) stays world v1 only.

First inspection in Webots (5 Dec 2026): cf235 orbits the water tank, 8/8 camera positions reached; details in the
task5 README.

## Eval-v2 results (5 Dec 2026)

`python3 run_eval.py --world world_v2.json --tag eval-v2` (prompt v3, commit 482eb0a): 51 requests in about 75 min.
Full report: [pipeline/results/eval_eval-v2.md](../pipeline/results/eval_eval-v2.md); summary and discussion in
[05_results.md](05_results.md#eval-v2-world-v2-5-dec-2026).

## Changes after eval-v2 (v2.1)

Eval-v2 stays the reported result for the world as it was. Three changes came out of its error analysis:

| Change | Why (eval-v2) |
|---|---|
| The "drone is busy" message (A2) suggests only drones that have the needed capability and enough range; if none, it says to refuse | It suggested cf231 (no camera) for an inspection; the model followed it and a possible request was refused (request 28) |
| `reasoning` is always required (schema v0.2, prompt line) | Refusals without `reasoning` cost a correction round or ended as a system refusal (requests 34, 37, 45) |
| Places have readable labels in the prompt ("emergency: emergency department (ER), separate building") | "Emergency department" and "ER" were read as the hospital in 5 of 11 errors; parcels had labels, places only code names |

Prompt v3.1 = v3 + place labels + the `reasoning` line. Because these changes were made after looking at the
eval-v2 errors, they are tested on the same 51 requests **and** on 17 new requests written afterwards
(`pipeline/commands_eval_v2_new.txt`), which were not used while making the changes:

```bash
python3 run_eval.py --world world_v2.json --tag eval-v2.1
python3 run_eval.py --world world_v2.json --tests commands_eval_v2_new.txt --tag eval-v2.1-new
```

## Eval-v2.1 results (5 Dec 2026)

Reports: [eval_eval-v2.1.md](../pipeline/results/eval_eval-v2.1.md) (51 known requests),
[eval_eval-v2.1-new.md](../pipeline/results/eval_eval-v2.1-new.md) (17 new requests). With up to 3 correction rounds:
41/51 (80 %) and 12/17 (71 %) correct, 0 unsafe passes, must-refuse 10/10 and 4/4. The model alone improved from
31 % to 61 % because it now refuses impossible requests itself, but false refusals rose from 1 to 7 of 36. Causes:
two prompt examples were identical to test requests (request 27 copied the example's "helipad is closed" although it
was open), and the model kept a drone that could not do the job through all correction rounds (3, 5, 23, 30; new 6, 7).

## Prompt v3.2 and the allocator setting (RQ3)

**Prompt v3.2:** three new examples (an ordered delivery + inspection, a parallel delivery + inspection, a refusal
for a place that does not exist). No example request, and no example delivery job, appears in any test set; the
refusal does not depend on a state that can change. `run_eval.py` stops if an example request is also a test request.

**Allocator** (`pipeline/allocator.py`, option `--allocator`): the model decides *what* is done; code chooses *which
drone*. All assignments of the mission's drone chains to suitable drones (capability, payload, idle, battery over the
whole chain) are tried and the shortest is taken; drones named in the request are kept and left to the validators;
order and `after` stay as written. If no assignment works, the mission goes to the validators unchanged (fail closed).
Checked before any model run: 46 of 46 ideal missions with randomly wrong (also invented) drones were repaired to valid,
correct missions at the best distance.

Two ways it appears in the reports:
- **`allocator k=0`** (every world v2 report): the same first answer with the drones re-chosen, then the validators
  without correction, paired with "LLM only" and "validators k=0".
- **`--allocator` run:** the allocator runs on every round, with correction, as a separate run.

**Hypotheses, written before the runs (5 Dec 2026, 23:30):**
1. Allocation of correct missions is about 1.00 × the best distance (eval-v2.1: 1.19 ×).
2. False refusals caused by a drone kept through all rounds (C1/E1 loops) disappear; false refusals with up to 3
   rounds fall below eval-v2.1's 7 of 36.
3. Accuracy with up to 3 rounds is higher with the allocator than without, on the same requests.
4. Fewer correction rounds, so a lower mean time per request.
5. Errors of meaning do not change: "emergency room" vs. ER, ignored "then", replaced objects, invented facts.
6. Unsafe passes with validators stay 0.

Runs with prompt v3.2 (no return yet; tag `prompt-v3.2`): `eval-v3.2`, `eval-v3.2-new`, `eval-v3.2-alloc`,
`eval-v3.2-alloc-new`.

## Return to the start position (v3.3, 6 Dec 2026)

Requirement from the team: after its mission, every drone flies back to its start position and lands there, as a
real fleet returns to its pads. World v2 has `"return_to_start": true`; world v1 is unchanged.

- **Code adds the return, not the model:** the mission language is unchanged. `geometry.py` counts the way back, so the
  battery rule E1, the allocator, scoring and the safety check all include it; the 4D compiler adds a return leg before
  each landing, planned and checked like every other leg.
- **Prompt v3.3:** says that drones fly back by themselves, that the way back counts against the range, and to prefer
  the drone with the shortest whole route; the inspection flights in the prompt include the climb to the camera height.
  The model's range arithmetic and rule E1 agree on all 132 single jobs.
- **Examples:** the allocator re-chose the drones of three world v2 examples (with the way back, cf236 no longer has
  the battery for the antenna mast).
- **Compiler battery check:** now uses the distance the drone really flies (its waypoints) and the time it really
  stands still, with a tolerance of 0.5 percentage points for grid and time-step rounding; before, it counted the
  cube-by-cube path, which overstated the distance.
- **Effect on the test sets:** no possible request becomes impossible, so the expected outcomes stay valid. But the
  rule "nearest suitable drone" is no longer almost always the best: in 17 of 41 possible requests of the main set it
  is not, up to 1.5 × the best distance. Allocation becomes a real decision for RQ3 without a second layout.
- **Checked:** 68/68 ideal missions valid, correct and safe; 46/46 scrambled missions repaired by the allocator; a
  plan flown against the simulator stand-in ended with both drones back at their start, 8/8 camera positions. The
  straight-line test planner flies some ways home through obstacles (refused, fail closed); 4DPlanning plans around them.
- **Practical benefit:** after a flight the drones are back at their start positions, so the next mission can fly
  without restarting the simulator.

**Allocator fix (found in eval-v3.2-alloc):** the allocator also moved incomplete chains. Example: the model wrote
t1-t5 for cf231 and a stray `land` for the non-existent cf311; the allocator gave cf231's job to cf233 and the lone
`land` to cf231, so the feedback named drones the model had not chosen and hid the real error (cf311 does not exist),
and the corrections looped. Now only complete chains (one takeoff first, one land last) are moved; otherwise the
mission is left unchanged and the validators report the model's own mistake. eval-v3.2-alloc and eval-v3.2-alloc-new
were run with the faulty version and are not used for RQ3; the offline setting "allocator k=0" in eval-v3.2 is
affected only for first answers with incomplete chains (they are refused either way).

**Prompt wording:** in eval-v3.2 the model sometimes ended an inspection drone without `land` and kept doing so in
every correction round. The return rule therefore says explicitly that every drone still ends with its own `land`.

**Review before the mid-term (6 Dec 2026):** correction rounds now send the prompt, the latest answer and its errors
only (the whole history could exceed the 4096-token context in world v2, and Ollama then drops the message with the
request first); A1/A2/E1 hints name only drones that can really fly the tasks; Q1 messages say how to fix the
structure. These change the correction rounds, so v3.3 results are compared with eval-v3.2 with this in mind.

**Additional hypothesis (written before the runs):** 7. With the way back counted, the gap between the model's drone
choice and the best assignment is larger than in eval-v2.1, and the allocator closes it.

Runs (prompt and validators frozen after this; tag `prompt-v3.3`):

```bash
python3 run_eval.py --world world_v2.json --tag eval-v3.3
python3 run_eval.py --world world_v2.json --tests commands_eval_v2_new.txt --tag eval-v3.3-new
python3 run_eval.py --world world_v2.json --allocator --tag eval-v3.3-alloc
python3 run_eval.py --world world_v2.json --tests commands_eval_v2_new.txt --allocator --tag eval-v3.3-alloc-new
```

## Not done yet

- Flight subset for RQ4: about 10 correct missions from eval-v2 (two or three drones at once, each inspection
  pattern, a route past the helipad area, a "then" mission).
- Spoken versions of the requests (RQ1) and runs with 2 and 4 drones (RQ4).
- Sequences where one request changes the state for the next (the current dynamic tests set the state per request).

## World v3: the Webots campus scene (6 Dec 2026)

`pipeline/world_v3.json` is world v2 with the layout of the Webots scene `crazyflie_campus.wbt` in the simulator
repository (FEDT-Bigrid-UAS-topic11, `cps.asset.crazyflie/simulation/ds-crazyflies-ext/`). World v1 and world v2 and
their results are unchanged.

- **Helipads:** every drone parks on its own 0.2 m × 0.2 m pad; all eight in one row at y = 0.9 m, x = −1.8 … 1.7 m,
  0.5 m apart (cf231 west … cf238 east).
- **Buildings** (`"buildings"`, obstacles with collision geometry in Webots, up to their height in the planner):

  | Building | Centre (x, y) [m] | Footprint [m] | Height [m] |
  |---|---|---|---|
  | main_hospital | (0.0, −1.0) | 0.6 × 0.35 | 1.3 |
  | pharmacy_building | (0.95, 1.65) | 0.3 × 0.3 | 1.1 |
  | laboratory_building | (−1.1, −0.75) | 0.3 × 0.3 | 0.9 |
  | emergency_building | (1.0, −1.05) | 0.35 × 0.3 | 0.7 |

- **Inspection objects** are also solid in the scene (they were already obstacles in the planner).
- **Planner:** `planner4d.py` adds `buildings` to the obstacles of the 4DPlanning map and of its own airspace check.
- **Checked:** no pad, place or camera position lies in an obstacle; every place and inspection start is reachable from
  every pad at cruise height; 12 of 88 straight pad-to-target lines cross a building, so those routes need 4DPlanning.
- The test sets were written for world v2: with the new start positions, routes and battery margins change, so the
  expected outcomes must be checked before an evaluation with `--world world_v3.json`.
