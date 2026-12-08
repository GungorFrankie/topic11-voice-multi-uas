#!/usr/bin/env python3
"""
panel.py - local control panel for the Topic 11 pipeline (opens in the browser).

    python3 ui/panel.py                 # then open http://127.0.0.1:8600 (opened automatically)

Simulator: choose the scene (World 1 or the campus of World 2), start and stop Webots, see all eight drones.
Mission:   type a request -> local LLM + validators with correction rounds -> 4D compiler -> fly in Webots,
           with a live top-down map. A plan can be previewed on the map without the simulator.

The panel calls the pipeline's own code (generate_mission.run_one, validators.validate, planner4d.compile4d,
fly_4d.py), so every run is the same as on the command line and is logged to the same files
(pipeline/logs/llm_runs.csv, pipeline/logs/pipeline_runs.csv, flight logs in pipeline/logs).
Only the Python standard library and `requests` are needed; it listens on 127.0.0.1 only.

Options: --sim DIR (simulator, default ~/FEDT-Bigrid-UAS/cps.asset.crazyflie), --planner PATH (4DPlanning
preflight_plan), --port 8600, --no-browser.
"""
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from argparse import Namespace
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
PIPE, COMP = ROOT / "pipeline", ROOT / "task5_compiler"
sys.path[:0] = [str(PIPE), str(COMP)]
import generate_mission as gm                       # noqa: E402  (Tasks 3 + 4)
import planner4d                                    # noqa: E402  (Task 5)
import run_pipeline as rp                           # noqa: E402  (same latency log as the command line)
from check_missions import load_schema              # noqa: E402
from validators import validate                     # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evals import EvalRunner                       # noqa: E402  (Evaluation tab)
import evals as evals_mod                         # noqa: E402  (export / import)
from voice import Voice                           # noqa: E402  (Task 6: microphone and Speech tab)

WORLDS = {"v1": PIPE / "world.json", "v2": PIPE / "world_v2.json"}
WORLD_NAMES = {"v1": "World 1 (default scene)", "v2": "World 2 (campus scene)"}
SCENE = Path("simulation/ds-crazyflies-ext")
DRONES = [f"cf{i}" for i in range(231, 239)]


def fleet(world):
    """One row per drone for the panel: what it can do, how much it can carry, its battery and (World 2) its range.
    Battery and status are the values of the world file; the simulator does not model the battery."""
    lim = world.get("limits", {})
    v2 = "battery_use" in lim
    if v2:
        import geometry
    rows = []
    for u in world["uas"]:
        caps = u.get("capabilities", ["carry"])
        limit = lim.get("reserve_pct") if v2 else lim.get("min_battery_pct")
        rows.append({"id": u["id"], "status": u.get("status", "idle"),
                     "can": " + ".join({"carry": "carry", "inspect": "camera"}.get(c, c) for c in caps),
                     "payload_g": u.get("payload_limit_g", 0), "battery_pct": u.get("battery_pct"),
                     "limit_pct": limit, "low": v2 and geometry.range_m(world, u) <= 0 or
                     (not v2 and limit is not None and u.get("battery_pct", 100) < limit),
                     "range_m": round(geometry.range_m(world, u), 1) if v2 else None,
                     "x": u["position"]["x"], "y": u["position"]["y"]})
    return rows
HOST, FIRST_PORT = "http://127.0.0.1", 5000
SUDO_CLEAN = "cd {sim} && sudo rm -rf .runtime && mkdir .runtime"
LOG = ROOT / "ui" / "logs" / "simulator.log"         # output of a simulator started from the panel


def now():
    return datetime.now().strftime("%H:%M:%S")


# ------------------------------------------------------------------------------------------------ simulator
class Simulator:
    def __init__(self, sim_dir):
        self.dir = Path(sim_dir).expanduser()
        self.proc, self.log, self.hint, self.busy = None, deque(maxlen=60), "", ""
        self.drones, self.lock = {}, threading.Lock()
        self.pool = ThreadPoolExecutor(len(DRONES))
        threading.Thread(target=self._poll, daemon=True).start()

    # -- scene: which world file Webots will load
    def wbt(self, name="crazyflie.wbt"):
        return self.dir / SCENE / name

    def scene(self):
        try:
            if self.wbt().read_bytes() == self.wbt("crazyflie_campus.wbt").read_bytes():
                return "v2"
            if "campus" in self.wbt().read_text(errors="ignore")[:2000].lower():
                return "modified"                        # a campus scene that is not the current campus file
            r = subprocess.run(["git", "-C", str(self.dir), "diff", "--quiet", "HEAD", "--", str(SCENE / "crazyflie.wbt")])
            return "v1" if r.returncode == 0 else "modified"
        except OSError:
            return "missing"

    def set_scene(self, world):
        if world == self.scene():
            return
        if world == "v2":
            shutil.copyfile(self.wbt("crazyflie_campus.wbt"), self.wbt())
        else:
            subprocess.run(["git", "-C", str(self.dir), "checkout", "--", str(SCENE / "crazyflie.wbt")], check=True)
            if self.scene() != "v1":                     # git itself holds a campus scene as the default world
                raise RuntimeError("the default world in the simulator's git repository is a campus scene (an earlier "
                                   "commit overwrote crazyflie.wbt). Apply sim_world_v2_restore_default.patch, commit it, "
                                   "then start again.")
        self.say(f"scene set to {WORLD_NAMES[world]}")

    # -- drones
    def _status(self, uas):
        url = f"{HOST}:{FIRST_PORT + int(uas[2:]) - 231}/status"
        try:
            # 3 s: during a flight the control services can answer slowly; a short timeout made the panel show
            # "no answer" although the drones were still flying (6 Dec 2026)
            s = requests.get(url, timeout=3).json()
            p = (s.get("telemetry") or {}).get("position") or [None] * 3
            return {"ok": bool(s.get("connected")) and not s.get("error"), "phase": s.get("phase"), "error": s.get("error"),
                    "x": p[0], "y": p[1], "z": p[2], "t": s.get("sim_time")}
        except (requests.RequestException, ValueError):
            return {"ok": False, "phase": None}

    def _poll(self):
        misses = {u: 0 for u in DRONES}
        while True:
            res = dict(zip(DRONES, self.pool.map(self._status, DRONES)))
            with self.lock:
                for u, d in res.items():
                    if d.get("phase") is None and self.drones.get(u, {}).get("phase") is not None and misses[u] < 3:
                        misses[u] += 1                   # keep the last known state through short gaps
                        res[u] = dict(self.drones[u], stale=True)
                    elif d.get("phase") is not None:
                        misses[u] = 0
                self.drones = res
            time.sleep(1.0)                              # once a second: light load next to the flight script

    def answering(self):
        return any(d.get("phase") is not None for d in self.drones.values())

    def ready(self):
        return all(d.get("ok") for d in self.drones.values()) and len(self.drones) == len(DRONES)

    # -- start / stop
    def say(self, line):
        self.log.append(f"{now()}  {line.rstrip()}")

    def _lines(self, proc):
        """Follow the launcher's log file while it runs."""
        with open(LOG, errors="replace") as f:
            while True:
                line = f.readline()
                if line:
                    yield line
                elif proc.poll() is not None:
                    yield from f.readlines()
                    return
                else:
                    time.sleep(0.3)

    def _read(self, proc):
        for line in self._lines(proc):
            self.say(line)
            low = line.lower()
            if "password" in low or "terminal is required" in low:
                self.hint = ("Docker needs sudo here, and the panel cannot type a password. Either add yourself to "
                             "the docker group once (sudo usermod -aG docker $USER, then log out and in), or start the "
                             "simulator in a terminal; the panel still shows it and flies missions.")
        code = proc.wait()
        self.say(f"launcher ended (exit code {code})")
        if code not in (0, 130, -2) and not self.hint:
            self.hint = ("The simulator did not start. If old sockets are left from a crash, clean up once in a terminal: "
                         + SUDO_CLEAN.format(sim=self.dir))
        self.busy = ""

    @staticmethod
    def docker_ok():
        """The launcher uses docker, or sudo docker; the panel has no terminal to type a sudo password."""
        try:
            probe = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=15)
            if probe.returncode == 0:
                return True, ""
            if subprocess.run(["sudo", "-n", "docker", "info"], capture_output=True, timeout=15).returncode == 0:
                return True, ""
        except (OSError, subprocess.TimeoutExpired) as e:
            return False, f"Docker is not available ({e})."
        if "permission denied" in (probe.stderr or "").lower():
            return False, ("Docker needs sudo on this computer, and the panel cannot type a password. One-time fix in a "
                           "terminal: sudo usermod -aG docker $USER, then close all WSL terminals and run wsl --shutdown "
                           "in Windows. Until then, start the simulator in a terminal; the panel still sees it and flies missions.")
        return False, "Docker is not running. Start Docker (sudo service docker start), then press Start again."

    def clean_runtime(self):
        """Remove leftovers of an earlier run; returns the entries that only root can remove."""
        rt, stuck = self.dir / ".runtime", []
        rt.mkdir(exist_ok=True)
        for p in rt.iterdir():
            try:
                shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
            except OSError:
                stuck.append(p.name)
        return stuck

    def start(self, world, headless=False, force=False):
        if self.proc and self.proc.poll() is None or self.answering():
            return False, "The simulator is already running. Stop it first."
        if not (self.dir / "controller/cf.PyControl/bin/start_dssim_docker.sh").exists():
            return False, f"Simulator not found in {self.dir}. Start the panel with --sim DIR."
        self.hint = ""
        ok, why = self.docker_ok()
        if not ok:
            return False, why
        self.set_scene(world)
        stuck = self.clean_runtime()
        if stuck and not force:
            return False, ("Leftovers of an earlier run belong to root (" + ", ".join(stuck[:4]) + "). Run once in a "
                           "terminal, then press Start again:\n  " + SUDO_CLEAN.format(sim=self.dir))
        cmd = ["bash", "controller/cf.PyControl/bin/start_dssim_docker.sh", "webots"] + (["--headless"] if headless else [])
        self.say("$ " + " ".join(cmd))
        # output to a file, not a pipe: with a pipe, closing the panel would break the simulator's output
        LOG.parent.mkdir(exist_ok=True)
        out = open(LOG, "w")
        self.proc = subprocess.Popen(cmd, cwd=self.dir, stdout=out, stderr=subprocess.STDOUT, text=True,
                                     stdin=subprocess.DEVNULL, start_new_session=True)
        out.close()
        self.busy = "starting"
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        return True, "Starting; wait for READY (about 1 minute)."

    def stop(self):
        if self.proc and self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGINT)              # like Ctrl+C: the launcher stops its containers
            self.busy = "stopping"
            return True, "Stopping (up to 30 s)."
        info = self.dir / ".runtime/launcher.json"
        if info.exists():                                        # started in a terminal
            try:
                os.kill(json.loads(info.read_text())["pid"], signal.SIGINT)
                self.busy = "stopping"
                return True, "Sent Ctrl+C to the launcher that was started in a terminal."
            except (OSError, ValueError, KeyError) as e:
                return False, f"Could not stop it ({e}). Press Ctrl+C in its terminal."
        return False, "No running simulator found. If Webots is still open, press Ctrl+C in its terminal."

    def state(self):
        with self.lock:
            drones = dict(self.drones)
        if self.busy == "starting" and self.ready():
            self.busy = ""
        if self.busy == "stopping" and not self.answering() and not (self.proc and self.proc.poll() is None):
            self.busy = ""
        return {"scene": self.scene(), "answering": self.answering(), "ready": self.ready(), "busy": self.busy,
                "by_panel": bool(self.proc and self.proc.poll() is None), "log": list(self.log)[-40:],
                "hint": self.hint, "dir": str(self.dir), "drones": drones}


# ------------------------------------------------------------------------------------------------ mission job
class Job:
    """One request through the pipeline. Only one job runs at a time."""

    def __init__(self, n, opts, world):
        self.n, self.opts, self.t0 = n, opts, time.time()
        self.world = world                               # the world file, or the fleet as the simulator shows it now
        self.stage, self.message, self.mission, self.result = "llm", "The language model is writing the mission ...", None, None
        self.stamp, self.rounds_cache, self.plan, self.plan_file, self.row = None, {}, None, None, {}
        self.fly_proc, self.fly_lines, self.fly_result = None, [], {}
        self.return_file = None                          # second plan: back to the start positions
        self.cancel = threading.Event()                  # Stop planning

    # rounds are read back from the files run_one writes, so they also show up while the model is still working
    def _stamp_guess(self):
        llm = PIPE / "logs" / "llm"
        for p in sorted(llm.glob("*_prompt.txt"), reverse=True)[:20]:
            if p.stat().st_mtime >= self.t0 - 1 and self.opts["request"] in p.read_text(errors="ignore"):
                return p.name[: -len("_prompt.txt")]
        return None

    def rounds(self):
        stamp = self.stamp or self._stamp_guess()
        if not stamp:
            return []
        out, llm = [], PIPE / "logs" / "llm"
        for r in range(4):
            f = llm / f"{stamp}_answer{r}.txt"
            if not f.exists():
                break
            key = (f.name, f.stat().st_mtime)
            if key not in self.rounds_cache:
                alloc = llm / f"{stamp}_answer{r}_alloc.json"
                try:
                    m = json.loads(alloc.read_text()) if alloc.exists() else gm.extract_json(f.read_text().split("\n\n----- thinking")[0])
                    errs = validate(m, self.world)
                except (ValueError, json.JSONDecodeError) as e:
                    m, errs = None, [{"rule": "S0", "task": "", "message": f"the answer is not a JSON object ({e})."}]
                self.rounds_cache[key] = {"round": r, "mission": m, "errors": errs, "allocator": alloc.exists()}
            out.append(self.rounds_cache[key])
        return out

    def public(self):
        fly = {"running": bool(self.fly_proc and self.fly_proc.poll() is None), "lines": self.fly_lines[-200:],
               "result": self.fly_result}
        plan = None
        if self.plan:
            plan = {k: self.plan.get(k) for k in ("status", "reason", "min_distance_m", "closest_pair", "closest_at_s",
                                                  "repairs", "planning_time_s", "min_sep_m", "trajectories",
                                                  "camera_points", "history")}
        return {"n": self.n, "opts": self.opts, "stage": self.stage, "message": self.message, "elapsed": round(time.time() - self.t0),
                "rounds": self.rounds(), "mission": self.mission, "result": self.result, "plan": plan,
                "plan_file": str(self.plan_file) if self.plan_file else None, "fly": fly, "row": self.row}

    # ---- stages 1-3 (same steps and logs as run_pipeline.py)
    def run(self):
        o, t_all = self.opts, time.time()
        self.row = {"time": datetime.now().strftime("%Y%m%d_%H%M%S"), "request": o["request"], "sep_m": o["sep"]}
        try:
            requests.get(f"{gm.OLLAMA}/api/version", timeout=3)
        except requests.RequestException:
            return self._stop("error", "Ollama is not running. Start it with:  ollama serve")
        try:
            schema = load_schema(self.world)
            args = Namespace(prompt=gm.default_prompt(self.world), model=gm.DEFAULT_MODEL, no_format=False, think=False,
                             temperature=0.0, seed=42, ctx=gm.default_ctx(self.world), correct=o["rounds"], feedback="all", tag="panel",
                             allocator=o["allocator"] and self.world.get("version") == 2, cancel=self.cancel)
            t = time.time()
            result, mission = gm.run_one(o["request"], args, self.world, schema)
            gm.log_row(result)
            self.stamp, self.mission = result["time"], mission
            self.result = {k: result[k] for k in ("outcome", "rounds_used", "errors_per_round", "wall_s", "allocator", "file")}
            self.row.update(llm_s=round(time.time() - t, 2), rounds=result["rounds_used"], outcome=result["outcome"],
                            mission_file=result["file"])
            if self.cancel.is_set():
                return
            if not mission.get("tasks"):
                self.row["result"] = "refused by validators" if "system" in result["outcome"] else "refused by model"
                rp.finish(self.row, t_all, 1, mission.get("reasoning", ""))
                return self._stop("refused", ("The system refused: no valid mission after the correction rounds."
                                              if "system" in result["outcome"] else "The model refused the request.")
                                  + " " + mission.get("reasoning", ""))

            self.stage, self.message = "compile", "The 4D compiler is planning the flight ..."
            planner = o["planner"]
            out = PIPE / "plan4d_out" / self.row["time"]
            out.mkdir(parents=True, exist_ok=True)
            t = time.time()
            try:
                plan = planner4d.compile4d(mission, self.world, planner, o["sep"], workdir=out / "work")
            except Exception as e:                       # fail closed, as in run_pipeline.py
                plan = {"status": "REFUSED", "reason": f"compiler error: {e}", "history": []}
            if self.cancel.is_set():                     # stopped while the compiler was working: no plan to show
                return
            self.plan, self.plan_file = plan, out / "trajectories.json"
            self.plan_file.write_text(json.dumps(plan, indent=2))
            self.row["compiler_s"] = round(time.time() - t, 2)
            if plan["status"] != "OK":
                self.row["result"] = "refused by compiler"
                rp.finish(self.row, t_all, 1, plan.get("reason", ""))
                return self._stop("refused", "The compiler refused (fail closed): " + plan.get("reason", ""))
            try:
                planner4d.plot(plan, out / "trajectories.png", self.world)
            except Exception:                            # the figure is only a convenience
                pass
            self.row.update(repairs=plan["repairs"], planned_min_m=plan["min_distance_m"],
                            mission_end_s=max(w[-1]["t"] for w in plan["trajectories"].values()),
                            latency_to_flight_s=round(time.time() - t_all, 2), result="planned (not flown)")
            rp.finish(self.row, t_all, 0)
            sep = (f"closest {plan['min_distance_m']} m (required {o['sep']} m), {plan['repairs']} repairs"
                   if plan["min_distance_m"] is not None else "one drone, so no separation to check")
            back = ""
            if o["home"]:                                # a second plan: from where they land back to the start
                ret = planner4d.compile_return(plan, self.world, planner, o["sep"], workdir=out / "work_return")
                if ret and ret["status"] == "OK":
                    self.return_file = out / "trajectories_return.json"
                    self.return_file.write_text(json.dumps(ret, indent=2))
                    back = f" After the mission the drones fly back to their start ({max(w[-1]['t'] for w in ret['trajectories'].values()):.0f} s)."
                elif ret:
                    back = f" The way back was refused ({ret['reason']}): the drones stay where they land."
            self._stop("planned", f"Plan ready: {sep}.{back} Preview it on the map or fly it.")
        except gm.Cancelled:                             # Stop planning: the stage is already "stopped"
            pass
        except Exception as e:
            self._stop("error", f"{type(e).__name__}: {e}")

    def _stop(self, stage, message):
        if not self.cancel.is_set():                     # after Stop planning, "stopped" stays
            self.stage, self.message = stage, message

    def stop_planning(self):
        """Stop planning: shown at once; the model stops writing at its next word (the connection to Ollama is
        closed), a compiler that is already running finishes in the background and its plan is not used."""
        if self.stage not in ("llm", "compile"):
            return False, "Nothing is being planned."
        self.cancel.set()
        self.stage, self.message = "stopped", "Planning stopped. Change the request (or speak again), then Plan mission."
        return True, self.message

    # ---- stage 4: flight
    def fly(self):
        files = [self.plan_file] + ([self.return_file] if self.return_file else [])
        cmd = [sys.executable, "-u", str(COMP / "fly_4d.py"), *map(str, files), "--logs", str(PIPE / "logs")]
        self.fly_lines, self.fly_result = ["$ python3 fly_4d.py " + " ".join(str(f.relative_to(PIPE)) for f in files)], {}
        self.stage, self.message = "flying", "Flying in Webots ..."
        self.fly_proc = subprocess.Popen(cmd, cwd=COMP, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        threading.Thread(target=self._read_flight, daemon=True).start()

    def _read_flight(self):
        for line in self.fly_proc.stdout:
            line = line.rstrip()
            self.fly_lines.append(line)
            s = line.strip()
            for key, prefix in (("result", "Result:"), ("distance", "smallest REAL distance"), ("tracking", "tracking error"),
                                ("camera", "camera positions reached"), ("time", "real time used")):
                if s.startswith(prefix):
                    self.fly_result[key] = s
        code = self.fly_proc.wait()
        ok = code == 0
        self.stage = "flown" if ok else "flight_failed"
        self.message = (self.fly_result.get("result", "Flight finished.") if ok else
                        "The flight stopped: " + (self.fly_lines[-1] if self.fly_lines else f"exit code {code}"))

    def abort(self):
        if self.fly_proc and self.fly_proc.poll() is None:
            self.fly_proc.kill()                         # its flight threads would keep sending commands after Ctrl+C
            self.fly_lines.append("stopped from the panel")
            return True, ("Flight stopped: no more commands are sent. Drones may still be in the air - "
                          "restart the simulator before the next flight.")
        return False, "No flight is running."


# ------------------------------------------------------------------------------------------------ HTTP
class Panel:
    def __init__(self, args):
        self.sim, self.args = Simulator(args.sim), args
        self.job, self.n, self.ollama, self.ollama_t = None, 0, False, 0
        self.evals, self.server, self.voice = EvalRunner(), None, Voice()
        self.job_lock = threading.Lock()                 # one job at a time, also with two Plan clicks at once
        # closing the window stops the panel (--exit-when-closed, used by the desktop icon): every open page polls
        # /api/state with its own id and says goodbye when it is closed; a reload brings a new id within a second
        self.pages, self.pages_lock, self.page_ever = {}, threading.Lock(), False
        if getattr(args, "exit_when_closed", False):
            threading.Thread(target=self._watch_pages, daemon=True).start()

    def ollama_ok(self):
        if time.time() - self.ollama_t > 5:
            try:
                self.ollama = requests.get(f"{gm.OLLAMA}/api/version", timeout=1).ok
            except requests.RequestException:
                self.ollama = False
            self.ollama_t = time.time()
        return self.ollama

    def state(self):
        return {"sim": self.sim.state(), "ollama": self.ollama_ok(), "model": gm.DEFAULT_MODEL,
                "planner": str(Path(self.args.planner).expanduser()), "planner_found": Path(self.args.planner).expanduser().exists(),
                "job": self.job.public() if self.job else None, "evals": self.evals.status(), "voice": self.voice.status()}

    def world(self, name):
        w = json.loads(WORLDS[name].read_text())
        w["_fleet"] = fleet(w)
        return w

    def plan(self, body):
        if self.job and self.job.stage in ("llm", "compile", "flying"):
            return False, "A request is still being processed."
        if self.evals.running():         # one Ollama: a mission now would slow the run and distort its times
            return False, "An evaluation is running (Evaluation tab). Plan missions after it, or stop it first."
        w = body.get("world", "v1")
        req = (body.get("request") or "").strip()
        if w not in WORLDS or not req:
            return False, "Choose a world and type a request."
        planner = str(Path(self.args.planner).expanduser()) if body.get("planner") == "4d" else "straight"
        if planner != "straight" and not Path(planner).exists():
            return False, f"4DPlanning not found at {planner}. Choose 'straight lines' or start the panel with --planner."
        opts = {"request": req, "world": w, "rounds": max(0, min(3, int(body.get("rounds", 3)))),
                "allocator": bool(body.get("allocator")), "sep": float(body.get("sep", 0.4)), "planner": planner,
                "home": bool(body.get("home", True)), "start": "sim" if body.get("start") == "sim" else "file"}
        world = self.world(w)
        if opts["start"] == "sim":       # plan from where the drones are now (repeated flights without a restart)
            if self.sim.scene() != w:
                return False, (f"The simulator shows {WORLD_NAMES.get(self.sim.scene(), self.sim.scene())}, not "
                               f"{WORLD_NAMES[w]}. Choose that world, or plan from the start positions.")
            try:
                world, notes = rp.world_from_sim(world)
            except RuntimeError as e:
                return False, f"Cannot read the fleet from the simulator: {e}"
            opts["fleet"] = "; ".join(notes) or "all drones at their start positions"
        with self.job_lock:
            if self.job and self.job.stage in ("llm", "compile", "flying"):
                return False, "A request is still being processed."
            self.n += 1
            job = self.job = Job(self.n, opts, world)
        threading.Thread(target=job.run, daemon=True).start()
        return True, "started"

    def page_seen(self, page):
        if page:
            with self.pages_lock:
                self.pages[page], self.page_ever = time.time(), True

    def page_closed(self, page):
        with self.pages_lock:
            self.pages.pop(page, None)
        if getattr(self.args, "exit_when_closed", False):
            threading.Timer(4.0, self._exit_if_unused).start()   # a reload shows up again within a second

    def _busy(self):
        if self.evals.running():
            return "An evaluation is running. Stop it (or let it finish) before quitting the panel."
        if self.sim.proc and self.sim.proc.poll() is None:
            return "The simulator started from the panel is running. Stop it first."
        if self.job and self.job.fly_proc and self.job.fly_proc.poll() is None:
            return "A flight is running."
        return None

    def _exit_if_unused(self, window=120):
        """Stop the server when no page has been open for a while and nothing the panel started still runs.
        A minimised window still polls (browsers slow it down to about once a minute), so 'window' is 2 minutes."""
        with self.pages_lock:
            now = time.time()
            self.pages = {k: t for k, t in self.pages.items() if now - t < window}
            open_pages = len(self.pages)
        if open_pages or self._busy() or not self.server:
            return
        threading.Timer(0.2, self.server.shutdown).start()

    def _watch_pages(self):
        """Every 30 s: once a page has been open, stop when none is open any more and nothing still runs. This also
        stops the panel after an evaluation that outlasted its window, and after a browser crash (no goodbye)."""
        while True:
            time.sleep(30)
            try:
                if self.page_ever:                       # never before the first window has opened
                    self._exit_if_unused()
            except Exception as e:                       # the watchdog must not die
                print(f"page watchdog: {e}", file=sys.stderr, flush=True)

    def quit(self):
        """Quit button: the window closes at once. A flight and a simulator started from the panel are stopped; the
        server ends as soon as they have stopped. An evaluation goes on in the background and the server ends when it
        is done (on Windows, WSL could stop it if the panel were gone)."""
        if self.job and self.job.fly_proc and self.job.fly_proc.poll() is None:
            self.job.abort()
        if self.sim.proc and self.sim.proc.poll() is None:
            self.sim.stop()
        threading.Thread(target=self._quit_when_idle, daemon=True).start()
        if self.evals.running():
            return True, "The window closes; the evaluation goes on and the panel stops when it is done."
        return True, "Panel closed."

    def _quit_when_idle(self):
        while self._busy():
            time.sleep(2)
        if self.server:
            time.sleep(0.5)                              # let the answer to /api/quit go out first
            self.server.shutdown()

    def fly(self):
        j, s = self.job, self.sim.state()
        if not j or j.stage not in ("planned", "flown", "flight_failed"):
            return False, "Plan a mission first."
        if not s["ready"]:
            return False, "The simulator is not READY (all eight drones must answer)."
        if s["scene"] != j.opts["world"]:
            return False, (f"The simulator shows {WORLD_NAMES.get(s['scene'], s['scene'])}, but the plan is for "
                           f"{WORLD_NAMES[j.opts['world']]}. Restart the simulator with that world.")
        j.fly()
        return True, "flying"


def make_handler(panel):
    page = Path(__file__).with_name("panel.html")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, obj, code=200, ctype="application/json", filename=None):
            body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            if filename:                                 # a download (export)
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                return self.send(page.read_bytes(), ctype="text/html; charset=utf-8")
            if path == "/api/state":
                from urllib.parse import parse_qs, urlparse
                panel.page_seen(parse_qs(urlparse(self.path).query).get("page", [""])[0][:40])
                return self.send(panel.state())
            if path.startswith("/api/world/") and path.rsplit("/", 1)[1] in WORLDS:
                return self.send(panel.world(path.rsplit("/", 1)[1]))
            if path == "/api/evals/sets":
                return self.send(__import__("evals").test_sets())
            if path == "/api/evals/reports":
                return self.send(panel.evals.reports())
            if path == "/api/evals/report":
                from urllib.parse import parse_qs, urlparse
                name = parse_qs(urlparse(self.path).query).get("name", [""])[0]
                try:
                    return self.send(panel.evals.report(name).encode(), ctype="text/plain; charset=utf-8")
                except FileNotFoundError:
                    return self.send({"error": "no such report"}, 404)
            if path == "/api/evals/export":
                from urllib.parse import parse_qs, urlparse
                q = parse_qs(urlparse(self.path).query)
                names = [n for n in q.get("names", [""])[0].split(",") if n]
                try:
                    data, fname, ctype = evals_mod.export(names, q.get("format", ["zip"])[0], q.get("raw", ["0"])[0] == "1")
                except (FileNotFoundError, ValueError) as e:
                    return self.send({"error": str(e)}, 400)
                return self.send(data, ctype=ctype, filename=fname)
            if path in ("/api/speech/info", "/api/speech/audio"):
                from urllib.parse import parse_qs, urlparse
                q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                try:
                    if path == "/api/speech/info":
                        return self.send(panel.voice.sets_info(q.get("set", "v1"), q.get("speaker", "")))
                    data, ctype = panel.voice.audio(q.get("set", "v1"), q.get("speaker", ""), int(q.get("n", 0)))
                    return self.send(data, ctype=ctype)
                except (ValueError, FileNotFoundError) as e:
                    return self.send({"error": str(e)}, 400)
            if path == "/api/plan.png" and panel.job and panel.job.plan_file:
                png = panel.job.plan_file.with_name("trajectories.png")
                if png.exists():
                    return self.send(png.read_bytes(), ctype="image/png")
            self.send({"error": "not found"}, 404)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if self.path == "/api/bye":                  # sent by a page that is being closed (or reloaded)
                panel.page_closed(self.rfile.read(min(n, 100)).decode(errors="ignore").strip())
                return self.send({"ok": True})
            if self.path == "/api/evals/import":         # body = the ZIP archive itself
                if n > evals_mod.IMPORT_MAX:
                    return self.send({"ok": False, "message": "archive larger than 300 MB"})
                try:
                    r = evals_mod.import_zip(self.rfile.read(n))
                except ValueError as e:
                    return self.send({"ok": False, "message": str(e)})
                return self.send({"ok": True, "message": f"Imported {len(r['reports'])} report(s), {r['added']} file(s) in all"
                                  + (f"; {r['existing']} already here (kept)" if r["existing"] else "")
                                  + (f"; {r['ignored']} other file(s) ignored" if r["ignored"] else "") + ".", **r})
            if self.path.startswith("/api/speech/"):     # body = the audio itself
                from urllib.parse import parse_qs, urlparse
                route = urlparse(self.path).path
                q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                data, ctype = self.rfile.read(n), self.headers.get("Content-Type", "")
                try:
                    if route == "/api/speech/transcribe":
                        r = panel.voice.transcribe(data, ctype, q.get("world", "v1"), q.get("set"), int(q.get("n") or 0))
                        return self.send({"ok": True, **r})
                    if route == "/api/speech/save":
                        return self.send({"ok": True, **panel.voice.save(q.get("set", "v1"), q.get("speaker", ""),
                                                                         int(q.get("n") or 0), data, ctype)})
                except (ValueError, RuntimeError) as e:
                    return self.send({"ok": False, "message": str(e)})
                except Exception as e:                   # e.g. audio that cannot be decoded
                    return self.send({"ok": False, "message": f"{type(e).__name__}: {e}"})
                return self.send({"error": "not found"}, 404)
            body = json.loads(self.rfile.read(n) or b"{}")
            routes = {"/api/sim/start": lambda: panel.sim.start(body.get("world", "v1"), bool(body.get("headless")),
                                                                bool(body.get("force"))),
                      "/api/sim/stop": panel.sim.stop,
                      "/api/plan": lambda: panel.plan(body),
                      "/api/fly": panel.fly,
                      "/api/abort": lambda: panel.job.abort() if panel.job else (False, "No flight is running."),
                      "/api/plan/stop": lambda: panel.job.stop_planning() if panel.job else (False, "Nothing is being planned."),
                      "/api/evals/start": lambda: panel.evals.start(body.get("runs", [])),
                      "/api/evals/stop": panel.evals.stop,
                      "/api/quit": panel.quit}
            if self.path not in routes:
                return self.send({"error": "not found"}, 404)
            try:
                ok, msg = routes[self.path]()
            except Exception as e:
                ok, msg = False, f"{type(e).__name__}: {e}"
            self.send({"ok": ok, "message": msg}, 200 if ok else 409)

    return H


def main():
    ap = argparse.ArgumentParser(description="Local control panel: simulator, missions, live map.")
    ap.add_argument("--sim", default=str(Path.home() / "FEDT-Bigrid-UAS" / "cps.asset.crazyflie"))
    ap.add_argument("--planner", default=str(Path.home() / "4DPlanning" / "preflight_plan"))
    ap.add_argument("--port", type=int, default=8600)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--exit-when-closed", action="store_true",
                    help="stop the panel a few seconds after its last window is closed (desktop icon); never while an "
                         "evaluation, a flight or a simulator started from the panel is running")
    args = ap.parse_args()
    panel = Panel(args)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(panel))
    except OSError:
        sys.exit(f"Port {args.port} is in use: the panel is probably running already. Open http://localhost:{args.port}")
    panel.server = server
    url = f"http://127.0.0.1:{args.port}"
    print(f"Control panel: {url}   (Ctrl+C to quit; a simulator started from the panel keeps running)")
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\npanel closed")


if __name__ == "__main__":
    main()
