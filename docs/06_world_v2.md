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

## Prompt v3

Chosen automatically for world v2. The state lists, per drone, what it can do and its **range** in metres (battery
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

## Not done yet

- Test set and scoring for world v2 (`score.py` does not know `inspect` yet; `run_eval.py` runs world v1 only).
- Compiler and flight: `planner4d.py`, `fly_mission.py` and `run_pipeline.py` do not handle `inspect` or no-fly
  zones yet. Zone paths (for example pharmacy → emergency crosses the helipad area) are the compiler's job; the
  validators only check targets.
- Dynamic sequences (state changes between requests).
- The model has not been run on world v2 yet.
