# Control panel

A local program to run the pipeline without typing commands: start the simulator, plan a mission from a typed
request, preview it and fly it with a live map, and run and compare evaluations.

![Mission tab: a planned two-drone mission flying in Webots, with the plan on the map](../figures/panel_mission.png)

## Desktop icon

Once, from the repository:

```bash
bash ui/install_desktop.sh
```

| | Windows (WSL) | Linux |
|---|---|---|
| Creates | **Topic 11 Mission Planner** on the Windows desktop and in the Start menu | the same entry in the applications menu and on the desktop |
| Files | `ui/windows/` (copied to `%LOCALAPPDATA%\Topic11Panel`) | `ui/linux/` |
| Opens the panel in | a Chrome app window (own window and taskbar icon, no tabs); default browser without Chrome | Chrome or Chromium app window; default browser otherwise |

A double-click starts the panel in the background with `ui/start_panel.sh` (and Ollama, if it is not running), then
opens the window. When the panel is already running, it only opens the window. **Closing the window stops the panel**
a few seconds later, but not while an evaluation, a flight or a simulator started from the panel is still running,
because on Windows WSL can stop them once the panel is gone: the panel then stops by itself when that work has ended
and no window is open. The **Quit** button in the header closes the window at once, stops a flight and a simulator
started from the panel, and stops the panel when they have stopped; an evaluation goes on and the panel stops when
it is done. Reloading the page or closing one of two
windows does not stop it. A panel started from a terminal (`python3 ui/panel.py`) keeps running until Ctrl+C or Quit;
add `--exit-when-closed` to get the same behaviour as the icon. The panel's output goes to `ui/logs/panel.log`. If the panel does not answer within 45 s, the icon shows the
end of that log; on Windows the launcher also writes `%LOCALAPPDATA%\Topic11Panel\launch.log`. To see an error
directly, run `bash ui/start_panel.sh` in a terminal.

## From a terminal

```bash
cd ~/topic11-voice-multi-uas
python3 ui/panel.py              # opens http://127.0.0.1:8600 in the browser
```

Needs Ollama (`ollama serve`) for planning and the simulator for flying. Only the Python standard library and
`requests` are used; the server listens on 127.0.0.1 only. Ctrl+C closes the panel; a simulator started from the
panel keeps running and can be stopped later from the panel or from its terminal.

| Option | Default | |
|---|---|---|
| `--sim DIR` | `~/FEDT-Bigrid-UAS/cps.asset.crazyflie` | simulator folder |
| `--planner PATH` | `~/4DPlanning/preflight_plan` | 4DPlanning; without it, choose "straight lines" |
| `--port N` | 8600 | not 8765, 8080 or 5000–5007: the simulator uses those |
| `--no-browser` | | do not open the browser |

## Simulator tab

- **Scene:** World 1 (the default `crazyflie.wbt` from git) or the World 2 campus (`crazyflie_campus.wbt` copied over
  it). The scene is switched when the simulator starts, never while it runs.
- **Start / Stop:** runs the usual `start_dssim_docker.sh webots` (optionally `--headless`: no 3D window, faster) and
  stops it like Ctrl+C. Before starting, leftovers of an earlier run in `.runtime` are removed; if some belong to root,
  the panel shows the one `sudo` command to run first.
- Docker must work without a password prompt, because the panel has no terminal. If Docker needs sudo on your
  computer, either add yourself to the docker group once (`sudo usermod -aG docker $USER`, then `wsl --shutdown` in
  Windows) or start the simulator in a terminal as before: the panel still sees it.
- **Drones:** phase and position of cf231–cf238, read from their control services, with what each drone can do,
  its payload, battery and (World 2) range from the world file.

## Mission tab

1. Choose the world and type a request (or click an example), or click **Speak**, say the request and click **Stop**:
   Whisper writes it down on this computer (Chrome asks once for the microphone) and the mission is planned right
   away. The text is shown in the box and next to the button.
2. Options: correction rounds (0, 1, 3), drone choice by the LLM or by code (allocator, World 2 only), required
   separation, paths by 4DPlanning or straight lines, and two options for flying again without restarting Webots:
   - **Start:** *start positions* (from the world file) or *where the drones are now*: positions from the simulator;
     a drone that is still in the air is marked busy, so the model and the validators leave it out. Only when the
     simulator shows the same world.
   - **After the mission:** *back to start* (default) plans a second flight from where the drones land back to their
     start positions, checked like the mission itself; *stay at the last place* leaves them there. World 2 missions
     always end at the start positions (world rule).
3. **Plan mission:** the language model answers; every answer is checked by the validators, and the messages are
   shown round by round, as the model gets them. Then the mission per drone and the 4D plan: closest distance,
   repairs, mission time. **Stop planning** stops it at once: the model stops writing (the connection to Ollama is
   closed) and nothing of that request is shown or flown. Speaking a new request while one is being planned replaces
   it.
4. **Preview** plays the plan on the map (1×, 4×, 10×), without the simulator.
5. **Fleet** (under the map): one row per drone with status, what it can do (carry, camera), payload, battery and,
   in World 2, range (the distance it can still fly and land with the 20 % reserve). Drones that cannot fly are red.
   Battery and status come from the world file (the simulator has no battery model); while the simulator shows the
   same world, status and position are live.
6. **Fly in Webots** is enabled only when the simulator is READY and shows the plan's world. The map then shows the
   real drone positions; with *back to start* the way back follows right after the mission. **Stop flight** stops
   sending commands; restart the simulator afterwards.

Everything is logged as on the command line: `pipeline/logs/llm_runs.csv`, `pipeline/logs/pipeline_runs.csv`
(latency per stage), `pipeline/missions/`, `pipeline/plan4d_out/<time>/` (plan and figure) and the flight logs in
`pipeline/logs/`.

## Evaluation tab

![Evaluation tab: two reports of the first World 2 run compared side by side](../figures/panel_evaluation.png)

- **Runs to start:** world, test set, allocator (World 2), tag and, if needed, a smaller context window. Runs are
  collected in a queue; the preset fills it with World 1 and all four World 2 runs under one label
  (`eval-v1-<label>`, `eval-v2-<label>`, `eval-v2-new-<label>`, `eval-v2-alloc-<label>`, `eval-v2-alloc-new-<label>`).
- **Start queue** runs them one after another as one background process; it keeps running when the window or
  the panel is closed. Output: `ui/logs/eval_queue_<time>.log`.
- **Progress:** state and progress per run, the current request, an estimate of the time left, the end of the log.
  While a queue runs, *Plan mission* is locked: both would use the same Ollama, and the run's times would be wrong.
- **Stop running queue** stops it; starting the same runs again later continues where they stopped (`run_eval.py`
  skips requests already in `pipeline/logs/eval_<tag>.csv` and refuses a log written by another test set or prompt).
- **Reports:** every `pipeline/results/eval_*.md`; click one to read it, tick two to compare their tables side by side
  (e.g. the first World 2 run against the re-run, or with and without the allocator).
- **Print / save as PDF** prints the report (or comparison) on screen, without the rest of the panel.
- **Export** the ticked reports (none ticked = all), downloaded to your Downloads folder:

  | Format | Contains | For |
  |---|---|---|
  | Archive .zip | reports + `pipeline/logs/eval_<tag>.csv` (one row per request) | moving results to another computer |
  | Archive .zip, also every prompt and answer | the same + the runs' files in `pipeline/logs/llm/` | checking single answers later |
  | Table .csv (`;` for Excel in German, or `,`) / .json | one row per report and setting: correct, n, %, 95 % CI, unsafe passes, false refusals, time, sub-goals, allocation | spreadsheets, plots |

- **Import** an exported .zip on the other computer: its reports and logs are added; files that already exist are kept,
  and anything other than reports and logs in the archive is ignored.

Planned for January (Task 6): a microphone button in the Mission tab (recorded in the browser, transcribed with
Whisper on the processor) and a Speech tab that records spoken test requests for the spoken-vs-typed evaluation.

## Speech tab (Task 6)

Records the test requests for the spoken-vs.-typed evaluation (RQ1), one speaker at a time.

1. Enter your name (letters, digits, `-`, `_`) and choose the test set: World 1 (25), World 2 main set (51) or
   held-out set (17).
2. The request is shown in large letters. **Record**, read it as you would say it, **Stop**. Whisper then shows what it
   heard and the word error rate. **Play** to listen, **Save** to keep it and go to the next
   request. A new take replaces the old one; the numbered buttons show what is recorded and jump to a request.
3. Recordings are saved as `pipeline/speech/<set>/<speaker>/<NN>.webm` (NN = number in the test set). They stay
   on this computer: the folder is not committed.
4. Evaluate from a terminal, with Ollama running: `cd pipeline && python3 speech_eval.py --set v1`. See
   [docs/07_speech.md](../docs/07_speech.md).
