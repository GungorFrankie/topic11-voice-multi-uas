# Voice-driven Dynamic Multi-UAS Mission Planning with LLMs

Research Task in Air Transport and Logistics · Topic 11 · TU Dresden, Chair of Air Transport Technology and Logistics  
Team: Hüseyin Güngör, İlke Kök, Kshitij Virendra Mahajani · Supervisor: Tianxiong Zhang, M.Sc. · Winter term 2026/27

We are building a pipeline that turns a delivery request into missions for several small drones (UAS) and
flies them in the chair's Webots simulator. A local LLM writes the mission, rule-based validators check it and
send errors back for correction, and a mission compiler turns it into time-separated (4D) flight paths.
Speech input is planned for January 2027.

```
 spoken request ─► speech-to-text ─► local LLM ─► Mission JSON ─► validators ─► 4D compiler ─► Webots
   (Task 6,                          (Task 3)      (Task 2)        (Task 4)      (Task 5)      (Task 1)
    planned)                            ▲                              │
                                        └── error feedback, up to 3 rounds, otherwise refused
                                                     Task 7: evaluation of the whole chain
```

## Status (5 December 2026)

| Task (topic sheet) | Status | Where |
|---|---|---|
| 1 Simulation setup | Done: eight Crazyflies in Webots, first three-drone flight | [`task1_simulation/`](task1_simulation/), [docs/01_setup.md](docs/01_setup.md) |
| 2 Mission language | Done (schema v0.1): six actions, `after` ordering, refusal; 21 example missions | [docs/02_mission_language.md](docs/02_mission_language.md) |
| 3 Local LLM | Done: `qwen3:4b` via Ollama, two prompt versions, first test on 8 requests | [docs/03_llm_generation.md](docs/03_llm_generation.md) |
| 4 Validators and correction | Done: 10 rule groups, correction loop, fail closed | [docs/04_validators.md](docs/04_validators.md) |
| 5 Mission compiler (4D) | 4DPlanning + own separation check and delay repair; world v2: inspections, buildings, no-fly zones, return to start. Webots: two world v1 flights; campus scene for world v2 ready | [`task5_compiler/`](task5_compiler/README.md) |
| 6 Speech-to-text | Not started (planned for January 2027) | – |
| 7 Evaluation | eval-v1 (25 requests, world v1); world v2 first run (51 + 17 requests, allocation baselines, prompt v3.3; preliminary); re-run with the fixes of prompt v3.4 pending. Not yet covered: UAS counts, execution success over a flight subset, spoken requests | [docs/05_results.md](docs/05_results.md) |

### Deliverables

| Deliverable (topic sheet) | Status |
|---|---|
| Code repository | This repository |
| Demo video of the whole pipeline | Not yet in the repository |
| Research paper (10–12 pages, ≥ 20 references, PDF in OPAL) | Not started; [docs/references.md](docs/references.md) has 10 entries so far |
| Initial presentation | [`presentations/2026-11-17_initial/`](presentations/) |
| Mid-term presentation (8 Dec 2026) | In preparation |
| Final presentation (5 Feb 2027) | Open |

## Research questions (draft from the initial presentation)

Main question: can a local LLM turn spoken requests into safe, executable missions for several UAS, and how
much do external validators with automatic correction help?

| | Sub-question | Main metric |
|---|---|---|
| RQ1 | How often is the generated mission correct? | Mission generation accuracy |
| RQ2 | How much do validator feedback and correction improve this? | Accuracy and unsafe missions passed, with vs. without validators |
| RQ3 | How good are drone choice and task order compared with a baseline? | Task allocation quality |
| RQ4 | How do success and latency change with the number of UAS? | Execution success rate, end-to-end latency |

The questions and metrics are being refined with the supervisor for the mid-term presentation.

## Preliminary results

All numbers come from small tests with one model (`qwen3:4b`) on one laptop GPU (GTX 1650 Ti, 4 GB) and one
test world per run. They show that the pipeline works; most are not yet statistically meaningful.

- **Tasks 3–4 (8 requests, 15 Nov 2026):** correct missions went from 3/8 (prompt v1) to 4/8 (prompt v2) to 6/8
  (prompt v2 with validators and up to 3 correction rounds). With validators, no unsafe mission was accepted
  (without: 3 and 2). The correction rounds raised the mean time per request from 37 s to 93 s.
  Details: [docs/05_results.md](docs/05_results.md).
- **Evaluation set, first run (25 requests, 5 Dec 2026):** LLM only 16/25 correct with 8 unsafe missions passed;
  validators without correction 23/25 with none passed; validators with up to 3 correction rounds 24/25 with none
  passed (paired McNemar test against LLM only: p = 0.008). Most of the gain came from refusing invalid missions;
  correction turned only two invalid answers into valid missions. The remaining error is a request for a parcel
  that does not exist ("insulin"), which the model answered with a mission that passed the validators.
- **World v2, first run (51 + 17 requests, 6 Dec 2026, prompt v3.3, preliminary):** main set LLM only 66 % correct with
  12 unsafe missions passed; validators with up to 3 rounds 84 % with none passed (p = 0.004); drones chosen by code
  (allocator) 90 % (p = 0.031 against validators alone). The model chose the best drones in 13 of 28 valid missions,
  the allocator in 28 of 30. Cost: 8 of 35 possible requests refused, mostly because the model repeats the same error
  in every round; these are addressed in prompt v3.4. Held-out set: same direction. Details: [docs/05_results.md](docs/05_results.md#world-v2-first-run-6-dec-2026-prompt-v33).
- **Task 5 (20 Nov 2026, Webots):**

  | Run | Planned closest distance | Flown closest distance | Behind schedule | Tracking error mean / max |
  |---|---|---|---|---|
  | Two drones crossing at the same time (0.4 m required) | 0.60 m | 0.71 m | 0.00 s | 0.09 m / 0.41 m |
  | Whole chain: request → LLM → validators → compiler → flight | 1.00 m | 1.00 m | 0.00 s | 0.11 m / 0.42 m |

- **Latency:** request to flyable plan took 112–143 s in the whole-chain runs. Almost all of it is the LLM. The
  compiler took under 0.3 s. The model ran about 82 % on the GPU and 18 % on the CPU, and Webots ran at the same time.
- **4DPlanning:** we found two problems in the planner's output, described with minimal examples in
  [task5_compiler/README.md](task5_compiler/README.md):
  - It can report "0 colliding pairs" while two drones share a cell, so the compiler checks separation itself.
  - It writes paths in absolute time; read as relative paths, later legs wait twice.


Limits: small test sets written by the team (8 and 25 requests evaluated so far), a single model and seed, simplified Webots motion (not the real firmware), a dummy battery
value from the simulator, and no speech input yet.

## Setup

Full guide from a fresh Windows (WSL2) or Ubuntu computer: **[SETUP.md](SETUP.md)**. It covers Docker, the
simulator, Ollama, 4DPlanning and the Python packages. `bash scripts/check_setup.sh` shows what is still
missing. The scripts and the test stand-ins in [`tests/mocks/`](tests/mocks/) also run without simulator or GPU.

## Usage

**Control panel:** `bash ui/install_desktop.sh` once creates a Windows desktop icon (Chrome app window); or run `python3 ui/panel.py` and open http://localhost:8600. Simulator tab: choose
world 1 or the world v2 campus scene, start and stop Webots (optionally without the 3D window), see all eight drones.
Mission tab: type a request, follow the model's answers and the validator messages round by round, see the mission
and the 4D plan, preview the plan on a top-down map, and fly it with live drone positions. Evaluation tab: queue `run_eval.py` runs, follow them, read and compare the reports. It calls the same code as
the commands below and logs to the same files. Options: `--sim DIR`, `--planner PATH`, `--port 8600`. Details:
[ui/README.md](ui/README.md).


Run from `pipeline/`:

```bash
# Offline checks (no simulator, no LLM)
python3 check_missions.py                 # example missions against the schema
python3 validators.py --examples          # example missions against the validators

# Fly a hand-written mission (simulator running)
python3 fly_mission.py examples/valid/v2_two_deliveries_then.json

# LLM writes a mission, with up to 3 correction rounds (Ollama running)
python3 generate_mission.py "Bring the blood sample to the hospital." --correct 3

# Whole chain: request -> LLM -> validators -> 4D compiler -> flight (Ollama, simulator, 4DPlanning)
python3 run_pipeline.py "Bring the blood sample to the lab and the medicine to the hospital at the same time." --fly

# Small test set (8 requests), then score it
python3 generate_mission.py --batch commands.txt --correct 3 --tag v2-c3
python3 score.py --tag v2-c3

# Evaluation set (25 requests): LLM only vs. validators with 0/1/3 correction rounds; 1-2 h, no simulator
python3 run_eval.py --tag eval-v1         # report: results/eval_eval-v1.md

# World v2 (campus, inspections, buildings): 51 requests, prompt v3.4; about 1 h
python3 run_eval.py --world world_v2.json --tag eval-v2
```

Restart the simulator before every flight: the flight scripts refuse to fly if the drones are not at their
start positions.

## Repository layout

```
task1_simulation/   Task 1: first multi-drone flight
pipeline/           Tasks 2-4 and 7: mission schema, world model, examples, LLM generation, validators,
                    simple executor (altitude layers), scoring, whole-chain script, evaluation
task5_compiler/     Task 5: 4D compiler (planner4d.py), flight script (fly_4d.py), path checker
ui/                 control panel in the browser (panel.py + panel.html): simulator, missions, live map
scripts/            check_setup.sh, install_4dplanning.sh
tests/mocks/        stand-ins for the simulator and Ollama
docs/               documentation per task, results, references
figures/            plots and screenshots from our runs
presentations/      slides
```

## Design decisions

1. The LLM only translates the request into a mission. Deterministic code checks the mission and computes the paths.
2. Fail closed: a mission that is still invalid after the last correction round is refused, not flown.
3. The model runs locally (no cloud service). Temperature 0 and a fixed seed keep runs largely repeatable;
   GPU inference is not guaranteed to be bit-identical.
4. Every LLM call is logged (prompt, answer, tokens, time, errors per round) in `pipeline/logs/` (not committed).

## Documentation

| Page | Content |
|---|---|
| [SETUP.md](SETUP.md) | Installation, first runs, troubleshooting |
| [docs/01_setup.md](docs/01_setup.md) | Simulator interfaces and behaviour we found (Task 1) |
| [docs/02_mission_language.md](docs/02_mission_language.md) | Mission JSON, world model, examples, simple executor (Task 2) |
| [docs/03_llm_generation.md](docs/03_llm_generation.md) | Prompt, model settings, test set, logging (Task 3) |
| [docs/04_validators.md](docs/04_validators.md) | Rules, error messages, correction loop (Task 4) |
| [task5_compiler/README.md](task5_compiler/README.md) | 4D compiler, 4DPlanning findings, flights (Task 5) |
| [docs/05_results.md](docs/05_results.md) | Results so far and the evaluation setup (Task 7) |
| [docs/06_world_v2.md](docs/06_world_v2.md) | World v2: campus with inspections, mixed fleet, buildings, no-fly zones, battery |
| [docs/references.md](docs/references.md) | Literature and software |
| [docs/simulator_clean_install.md](docs/simulator_clean_install.md) | Reinstalling or updating the simulator copy |

## Acknowledgements

The simulator is the Crazyflie digital twin from the chair's repository
[FEDT-Bigrid-UAS](https://github.com/ShaneCan/FEDT-Bigrid-UAS). We use a pinned copy of commit `0b01ccd`
with a few fixes: [FEDT-Bigrid-UAS-topic11](https://github.com/GungorFrankie/FEDT-Bigrid-UAS-topic11).
The 4D planner is [4DPlanning](https://github.com/amathsow/4DPlanning) by Sow et al. (2026). Neither is
included in this repository.

## License

No license has been chosen yet; it will be agreed with the chair. Until then, all rights remain with the authors.
