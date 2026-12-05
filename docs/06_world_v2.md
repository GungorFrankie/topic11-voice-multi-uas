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

## Not done yet

- Flight subset for RQ4: about 10 correct missions from eval-v2 (two or three drones at once, each inspection
  pattern, a route past the helipad area, a "then" mission).
- Spoken versions of the requests (RQ1) and runs with 2 and 4 drones (RQ4).
- Sequences where one request changes the state for the next (the current dynamic tests set the state per request).
