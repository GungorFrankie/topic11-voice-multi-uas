# Control panel

A local web page to run the pipeline without typing commands: start the simulator, plan a mission from a typed
request, preview it and fly it with a live map.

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

- **Scene:** world 1 (the default `crazyflie.wbt` from git) or the world v2 campus (`crazyflie_campus.wbt` copied over
  it). The scene is switched when the simulator starts, never while it runs.
- **Start / Stop:** runs the usual `start_dssim_docker.sh webots` (optionally `--headless`: no 3D window, faster) and
  stops it like Ctrl+C. Before starting, leftovers of an earlier run in `.runtime` are removed; if some belong to root,
  the panel shows the one `sudo` command to run first.
- Docker must work without a password prompt, because the panel has no terminal. If Docker needs sudo on your
  computer, either add yourself to the docker group once (`sudo usermod -aG docker $USER`, then `wsl --shutdown` in
  Windows) or start the simulator in a terminal as before: the panel still sees it.
- **Drones:** phase and position of cf231–cf238, read from their control services.

## Mission tab

1. Choose the world and type a request (or click an example).
2. Options: correction rounds (0, 1, 3), drone choice by the LLM or by code (allocator, world v2 only), required
   separation, paths by 4DPlanning or straight lines.
3. **Plan mission:** the language model answers; every answer is checked by the validators, and the messages are
   shown round by round, as the model gets them. Then the mission per drone and the 4D plan: closest distance,
   repairs, mission time.
4. **Preview** plays the plan on the map (1×, 4×, 10×), without the simulator.
5. **Fly in Webots** is enabled only when the simulator is READY and shows the plan's world. The map then shows the
   real drone positions. **Stop flight** stops sending commands; restart the simulator afterwards.

Everything is logged as on the command line: `pipeline/logs/llm_runs.csv`, `pipeline/logs/pipeline_runs.csv`
(latency per stage), `pipeline/missions/`, `pipeline/plan4d_out/<time>/` (plan and figure) and the flight logs in
`pipeline/logs/`.

Planned next: an Experiments tab (start `run_eval.py`, follow its progress, read the reports).
