# Voice-driven Dynamic Multi-UAS Mission Planning with LLMs

Research Task in Air Transport and Logistics · Topic 11 · TU Dresden, Chair of Air Transport Technology and Logistics  
Team: Hüseyin Güngör, İlke Kök, Kshitij Virendra Mahajani · Supervisor: Tianxiong Zhang, M.Sc. · Winter term 2026/27  
**Version 1.0** (6 December 2026) · [changes](CHANGELOG.md)

A request such as *"Bring the blood sample to the lab and the medicine to the hospital at the same time"* is turned
into missions for several small drones (Crazyflies), which then fly them in the chair's Webots simulator. A local
language model writes the mission, rule-based validators check it and send errors back for correction, and a
mission compiler turns it into time-separated (4D) flight paths. Speech input follows in January 2027.

![Control panel: a request planned as a two-drone mission and flown in Webots](figures/panel_mission.png)

## How it works

```
 spoken request ─► speech-to-text ─► local LLM ─► Mission JSON ─► validators ─► 4D compiler ─► Webots
   (Task 6,                          (Task 3)      (Task 2)        (Task 4)      (Task 5)      (Task 1)
    planned)                            ▲                              │
                                        └── error feedback, up to 3 rounds, otherwise refused
                                                     Task 7: evaluation of the whole chain
```

1. **The model only translates.** `qwen3:4b` runs locally with Ollama and writes the mission in a fixed JSON
   format. Everything after that is ordinary code: the validators check it, and the compiler computes the paths.
2. **Fail closed.** A mission that is still invalid after the last correction round is refused, never flown.
3. **Separation is checked by us.** The paths come from the 4D planner [4DPlanning](https://github.com/amathsow/4DPlanning);
   our compiler checks the distance between all drones again and delays a drone where needed.
4. **Repeatable runs.** Temperature 0 and a fixed seed; every model call is logged with prompt, answer, tokens,
   time and the validator errors of each round (`pipeline/logs/`, not committed).

**"Dynamic" in this project:** the fleet changes between requests (busy drones, battery levels, a no-fly zone that
opens), and every request is planned from the current state; the World 2 test sets have a *dynamic* category for this.
There is no re-planning while a mission is flying. Whether this is enough for the topic is an open decision with the
supervisor.

## Installation

Needed: Windows 11 with WSL2 (Ubuntu 24.04) or Ubuntu 22.04/24.04, an NVIDIA graphics card with at least 4 GB,
about 25 GB of disk space and 1–2 hours, mostly for downloads. The full guide, with a check after every step and a
troubleshooting table, is **[SETUP.md](SETUP.md)**. In short:

| Step | What | Command (in Ubuntu) |
|---|---|---|
| 1–3 | WSL2, NVIDIA driver (on Windows), Docker | see [SETUP.md](SETUP.md#step-1--ubuntu-on-windows-wsl2) |
| 4 | Simulator: Webots + ROS 2 with eight Crazyflies (Docker image, built once) | `git clone https://github.com/GungorFrankie/FEDT-Bigrid-UAS-topic11.git ~/FEDT-Bigrid-UAS` and the build command in SETUP.md |
| 5 | Language model | `curl -fsSL https://ollama.com/install.sh \| sh` and `ollama pull qwen3:4b` |
| 6 | This repository | `git clone https://github.com/GungorFrankie/topic11-voice-multi-uas.git ~/topic11-voice-multi-uas` and `sudo apt install -y python3-requests python3-jsonschema python3-matplotlib` |
| 7 | 4D planner | `bash scripts/install_4dplanning.sh` |
| 8 | Check everything | `bash scripts/check_setup.sh` |
| 9 | **Desktop icon** | `bash ui/install_desktop.sh` |

Step 9 puts **Topic 11 Mission Planner** on the desktop (on Windows also in the Start menu). A double-click starts
everything that is needed in the background and opens the control panel in its own window.

Only want to try the code? Steps 6 and 8 are enough: the offline checks and the stand-ins for the simulator and
the model in [`tests/mocks/`](tests/mocks/) run on any computer, without GPU.

## Using it

**Control panel** (desktop icon, or `python3 ui/panel.py` and http://localhost:8600), three tabs:

- **Simulator:** choose World 1 or the World 2 campus, start and stop Webots (optionally without the 3D window),
  see all eight drones.
- **Mission:** type a request, follow the model's answers and the validator messages round by round, see the
  mission and the 4D plan, play the plan on a map, fly it in Webots with live positions.
- **Evaluation:** queue evaluation runs, follow their progress, read the reports and compare two side by side.

Details: [ui/README.md](ui/README.md).

**Command line**, from `pipeline/` (the panel calls the same code and writes the same logs):

```bash
python3 check_missions.py                 # example missions against the schema (offline)
python3 validators.py --examples          # example missions against the validators (offline)

# Model writes a mission, with up to 3 correction rounds (Ollama running)
python3 generate_mission.py "Bring the blood sample to the hospital." --correct 3

# Whole chain: request -> model -> validators -> 4D compiler -> flight (Ollama, simulator, 4DPlanning)
python3 run_pipeline.py "Bring the blood sample to the lab and the medicine to the hospital at the same time." --fly

# Evaluation: model only vs. validators with 0/1/3 correction rounds, no simulator needed
python3 run_eval.py --tag eval-v1                                  # World 1, 25 requests, 1-2 h
python3 run_eval.py --world world_v2.json --tag eval-v2            # World 2, 51 requests, about 1 h
python3 run_eval.py --world world_v2.json --tag eval-v2-alloc --allocator   # drones chosen by code
```

Reports go to `pipeline/results/eval_<tag>.md`. A flight starts only if every drone is where the plan starts. For
repeated flights without restarting the simulator, add `--return-home` (a second plan flies the drones back to their
start positions after the mission) or `--from-sim` (plan from where the drones are now); the panel has both as options.

## Two test worlds

| World 1 (`pipeline/world.json`) | World 2, hospital campus (`pipeline/world_v2.json`) |
|---|---|
| Four places, three parcels, eight identical drones in the flight hall. Baseline for Tasks 1–5. | Mixed fleet (carry, camera, both), inspection jobs, four buildings, two no-fly zones, a battery estimate per route, urgent parcels. Built 1:1 as a Webots scene. |
| ![World 1: eight Crazyflies in the flight hall (Webots)](figures/world1_webots.png) | ![World 2 map](figures/world_v2_map.png) |

Details: [docs/02_mission_language.md](docs/02_mission_language.md) and [docs/06_world_v2.md](docs/06_world_v2.md).

## Results so far

All numbers come from one model (`qwen3:4b`) on one laptop GPU (GTX 1650 Ti, 4 GB) and test sets written by the
team. They are preliminary. Full tables, test sets and method: [docs/05_results.md](docs/05_results.md).

| Test | Model only | With validators (up to 3 rounds) | Drones chosen by code |
|---|---|---|---|
| World 1, 25 requests (5 Dec 2026) | 16/25 correct, 8 unsafe missions passed | 24/25, none passed (p = 0.008) | – |
| World 2, 50 of 51 requests scored, 1 timed out (6 Dec 2026, prompt P3) | 33/50 (66 %), 12 unsafe passed | 42/50 (84 %), none passed (p = 0.004) | 45/50 (90 %) without correction rounds (p = 0.031 against validators without correction, 39/50) |

All settings in a row are read from the same model answers (paired). "Unsafe" means the mission breaks our own rules
(battery, payload, names, order, no-fly zones), counted by a separate check that uses the same limits as the validators.

- **What the validators buy:** no mission that broke these rules was accepted in any run with validators. Most of the gain comes from
  refusing invalid missions; correction rounds turn fewer answers into valid missions than expected, and they cost time.
- **Drone choice:** in World 2 the model picked the best drones in 13 of its 28 correct missions, the allocator in 28 of
  its 30 (each counted over its own correct missions, so not paired).
- **Flights (Webots):** two drones crossing with 0.4 m required separation kept 0.71 m in flight; the whole chain
  from request to flight kept the planned 1.00 m with no delay. Request to flyable plan took 112–143 s, almost all of
  it the model; the compiler needed under 0.3 s.
- **4DPlanning:** we found two problems in the planner's output (a missed shared cell, paths in absolute time),
  described with minimal examples in [task5_compiler/README.md](task5_compiler/README.md).
- **Changes after the World 2 run** (prompt P4, clearer validator messages, answer length limit): described in
  [docs/review_first_run_world_v2.md](docs/review_first_run_world_v2.md); the re-run is in progress.

Limits: small test sets written by the team, a single model and seed, simplified Webots motion instead of the real
firmware, a dummy battery value from the simulator, and no speech input yet. All flights are in simulation; the results
say nothing yet about the safety of real flights.

## Status (6 December 2026)

| Task (topic sheet) | Status |
|---|---|
| 1 Simulation setup | Done: eight Crazyflies in Webots; [docs/01_setup.md](docs/01_setup.md) |
| 2 Mission language | Done: six actions, `after` ordering, refusal, 21 example missions; [docs/02_mission_language.md](docs/02_mission_language.md) |
| 3 Local LLM | Done: `qwen3:4b` via Ollama, prompts P1–P4; [docs/03_llm_generation.md](docs/03_llm_generation.md) |
| 4 Validators and correction | Done: 10 rule groups, correction loop, fail closed; [docs/04_validators.md](docs/04_validators.md) |
| 5 Mission compiler (4D) | Done: 4DPlanning plus our own separation check; World 1 flown in Webots; World 2 adds inspections, buildings, no-fly zones and return to start, with its campus scene in Webots; [task5_compiler/](task5_compiler/README.md) |
| 6 Speech-to-text | Planned for January 2027 |
| 7 Evaluation | World 1 and World 2 first runs done; re-run with prompt P4 in progress. Open: number of drones (RQ4), flight success over a subset, spoken requests |

| Deliverable | Status |
|---|---|
| Code repository | This repository |
| Initial presentation (17 Nov 2026) | [`presentations/2026-11-17_initial/`](presentations/) |
| Mid-term presentation (8 Dec 2026) | In preparation |
| Demo video, research paper (10–12 pages), final presentation (5 Feb 2027) | Open |

### Research questions

Can a local LLM turn spoken requests into safe, executable missions for several drones, and how much do external
validators with automatic correction help?

| | Question | Main metric |
|---|---|---|
| RQ1 | How often is the generated mission correct? | Mission generation accuracy |
| RQ2 | How much do validator feedback and correction improve this? | Accuracy and unsafe missions passed, with and without validators |
| RQ3 | How good are drone choice and task order compared with a baseline? | Task allocation quality |
| RQ4 | How do success and latency change with the number of drones? | Execution success rate, end-to-end latency |

## Repository layout

```
pipeline/           Tasks 2-4 and 7: schema, worlds, examples, model prompts, validators, allocator,
                    whole-chain script, evaluation and scoring; results/ holds the evaluation reports
task5_compiler/     Task 5: 4D compiler (planner4d.py), flight script (fly_4d.py), path checker
task1_simulation/   Task 1: first multi-drone flight
ui/                 control panel (panel.py, panel.html, evals.py) and the desktop icon (install_desktop.sh)
scripts/            check_setup.sh, install_4dplanning.sh
tests/mocks/        stand-ins for the simulator and Ollama
docs/               one page per task, results, references
figures/            screenshots and plots from our runs
presentations/      slides
```

## Documentation

| Page | Content |
|---|---|
| [SETUP.md](SETUP.md) | Installation step by step, first runs, troubleshooting |
| [ui/README.md](ui/README.md) | Control panel and desktop icon |
| [docs/01_setup.md](docs/01_setup.md) | Simulator interfaces and behaviour we found (Task 1) |
| [docs/02_mission_language.md](docs/02_mission_language.md) | Mission JSON, world model, examples (Task 2) |
| [docs/03_llm_generation.md](docs/03_llm_generation.md) | Prompts, model settings, logging (Task 3) |
| [docs/04_validators.md](docs/04_validators.md) | Rules, error messages, correction loop (Task 4) |
| [task5_compiler/README.md](task5_compiler/README.md) | 4D compiler, 4DPlanning findings, flights (Task 5) |
| [docs/05_results.md](docs/05_results.md) | Results and evaluation method (Task 7) |
| [docs/06_world_v2.md](docs/06_world_v2.md) | World 2: hospital campus |
| [docs/references.md](docs/references.md) | Literature and software |
| [docs/simulator_clean_install.md](docs/simulator_clean_install.md) | Reinstalling or updating the simulator copy |

## Acknowledgements

The simulator is the Crazyflie digital twin from the chair's repository
[FEDT-Bigrid-UAS](https://github.com/ShaneCan/FEDT-Bigrid-UAS). We use a pinned copy of commit `0b01ccd`
with a few fixes and the World 2 campus scene: [FEDT-Bigrid-UAS-topic11](https://github.com/GungorFrankie/FEDT-Bigrid-UAS-topic11).
The 4D planner is [4DPlanning](https://github.com/amathsow/4DPlanning) by Sow et al. (2026). Neither is
included in this repository.

## License

No license has been chosen yet; it will be agreed with the chair. Until then, all rights remain with the authors.
