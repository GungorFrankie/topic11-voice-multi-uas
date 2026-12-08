# Changes

## Unreleased

- **Speech input (Task 6):** spoken requests are turned into text locally with Whisper (`faster-whisper`, model
  `small`, CPU by default). Drone names that Whisper writes in other ways become `cf233` etc.; the world's names are
  given to Whisper as a hint. Panel: **Speak** button on the Mission tab (the text is shown before anything is
  planned) and a **Speech** tab to record the test requests per speaker. Command line: `run_pipeline.py --audio`,
  `speech.py`. Evaluation: `speech_eval.py` (word error rate, spoken vs. typed on the same requests, paired).
  SETUP.md step 10; `docs/07_speech.md`; a stand-in for tests without a microphone in `tests/mocks/faster_whisper/`.
  The audio is decoded by `speech.decode` (PyAV), so faster-whisper versions that call `av.open(metadata_errors=...)`
  also work with PyAV 14 and newer. After **Stop** the mission is planned right away (the text is shown for
  information); the Speak and Record buttons show a microphone; the Speech tab shows what Whisper heard after every
  recording, with the word error rate.
- **Stop planning** (Mission tab): stops a request while the model or the compiler is working; the panel asks
  Ollama in streaming mode so that closing the connection stops the model (same answer as before: same seed and
  temperature; the command line and the evaluations are unchanged). A new spoken request replaces one being planned.
- **Review fixes (8 Dec 2026):** the speech transcript cache is reused only with the same Whisper model, device and
  world vocabulary; the Speech tab checks the test set, speaker and request number of every audio request; two Plan
  clicks at once can no longer start two jobs; unused log fields `parsed` / `schema_ok` removed. Compiler: the
  default separation of `planner4d.py` is 0.4 m like the pipeline (all callers already passed 0.4 m, so no result
  changes), and the closest distance on the flown paths is reported (`flown_min_distance_m`).
- **Panel fix:** when Plan mission, Fly or Stop planning is refused (e.g. 4DPlanning not found), the reason stays
  on screen; before, the next refresh replaced it with the previous job's message.
- **Quit closes the window at once:** no message page. A flight and a simulator started from the panel are stopped;
  an evaluation goes on and the panel stops when it is done.
- **"Helipad" is now "landing pad"** (supervisor feedback, 7 Dec 2026): place `landing_pad` and no-fly zone
  `landing_pad_area` in World 2, the test sets, the examples and the map. Same position and rules; the reports of run
  r2 still show the old name.
- **Fleet details in the panel:** a table under the map with every drone's status, what it can do, payload, battery
  and range (World 2); the simulator's drone tiles show the same. Map labels with two underscores are written in full.
- **Results of run r2 in the repository:** all five reports, the README results and `docs/05_results.md`;
  reports print "p < 0.001" instead of "p = 0.000" and name the GPU.
- **Plan:** an LLM-based validator compared with the rule-based one (January 2027) and landing for pickup and
  drop-off are in the plan (README, `docs/04_validators.md`).

- **Repeated flights without restarting the simulator:** *After the mission: back to start* (`run_pipeline.py
  --return-home`, `planner4d.py --return-home`) plans a second flight from where the drones land back to their start
  positions, checked like the mission; *Start: where the drones are now* (`--from-sim`) plans from the positions the
  simulator reports and leaves out drones that are still in the air. `fly_4d.py` flies several plans in a row.
- **Export / import in the Evaluation tab:** reports as a table (CSV, JSON) or as a ZIP archive with the run logs
  (optionally every prompt and answer); an exported archive can be imported on another computer. Print / save as PDF
  for the report on screen.
- **Closing the panel window stops the panel** (desktop icon, `--exit-when-closed`), like Quit; not while an
  evaluation, a flight or a simulator started from the panel is still running, and not on a reload.

## Version 1.0 (6 December 2026)

First version, presented at the mid-term presentation on 8 December 2026.

- **Pipeline:** typed request → local LLM (`qwen3:4b` via Ollama) → Mission JSON → validators with up to three
  correction rounds (fail closed) → 4D compiler (4DPlanning plus our own separation check) → flight in Webots.
- **Two test worlds:** World 1 (four places, eight identical drones) and World 2 (hospital campus: mixed fleet,
  inspections, buildings, no-fly zones, battery per route, urgent parcels), each with its own Webots scene.
- **Mission language:** version 1.0 (World 1, six actions) and 1.1 (World 2, adds `inspect`).
- **Prompts:** P1 and P2 for World 1, P3 and P4 for World 2; defaults P2 and P4.
- **Drone choice by code** (`allocator.py`) as the comparison for the model's own choice (RQ3).
- **Evaluation:** `run_eval.py` with paired comparisons (model only, validators with 0/1/3 rounds, allocator),
  95 % intervals and McNemar tests; test sets of 25 (World 1) and 51 + 17 requests (World 2).
- **Control panel** with a desktop icon (Windows and Linux): simulator, missions with a live map, evaluation queue
  and reports.

Logs written before version 1.0 use the working names v1, v2, v3.3 and v3.4 for the prompts P1–P4; the scripts
accept both.

Planned for version 2.0 (final presentation, 5 February 2027): speech input (Task 6), spoken-request evaluation,
experiments with more drones (RQ4).
