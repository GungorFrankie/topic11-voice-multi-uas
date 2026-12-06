"""
evals.py - the control panel's Evaluation tab: queue run_eval.py runs, follow their progress, read the reports.

A queue is started as ONE detached shell chain (run 1 && run 2 && ...), like the nohup command in the README, so it
keeps running when the panel window or the panel itself is closed. Its state is kept in ui/logs/eval_queue.json and
read back by a restarted panel. Each run is resumable: run_eval.py skips requests already in logs/eval_<tag>.csv
(and refuses a log written by another test set or prompt).
"""
import csv
import json
import os
import re
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIPE = ROOT / "pipeline"
LOGS = ROOT / "ui" / "logs"
STATE = LOGS / "eval_queue.json"
WORLD_FILES = {"v1": "world.json", "v2": "world_v2.json"}
TAG_OK = re.compile(r"^[A-Za-z0-9._-]{1,60}$")


def test_sets():
    """Test sets in pipeline/: name, world, number of requests."""
    sys.path.insert(0, str(PIPE))
    from run_eval import load_tests
    out = []
    for f in sorted(PIPE.glob("commands_eval*.txt")):
        world = "v2" if "_v2" in f.name else "v1"
        out.append({"name": f.name, "world": world, "n": len(load_tests(str(f)))})
    return out


def rows_done(tag):
    f = PIPE / "logs" / f"eval_{tag}.csv"
    if not f.exists():
        return 0, []
    rows = list(csv.DictReader(open(f, newline="")))
    return len(rows), rows


def alive(pid):
    """True while the process runs; a finished child that was not reaped yet (zombie) counts as finished."""
    try:
        os.kill(pid, 0)
    except (OSError, TypeError):
        return False
    try:
        return Path(f"/proc/{pid}/stat").read_text().split(") ")[1][0] != "Z"
    except (OSError, IndexError):
        return True


class EvalRunner:
    def __init__(self):
        LOGS.mkdir(parents=True, exist_ok=True)

    # ---- queue state on disk, so a restarted panel finds a running queue
    def _load(self):
        try:
            return json.loads(STATE.read_text())
        except (OSError, ValueError):
            return None

    def running(self):
        if getattr(self, "proc", None) is not None:
            self.proc.poll()
        st = self._load()
        return bool(st and alive(st.get("pid")))

    def start(self, runs):
        if self.running():
            return False, "An evaluation queue is already running. Stop it first or wait until it is done."
        if not runs:
            return False, "Add at least one run to the queue."
        sets = {t["name"]: t for t in test_sets()}
        tags, cmds, plan = set(), [], []
        for r in runs:
            tag, world, tests = r.get("tag", ""), r.get("world"), r.get("tests")
            if not TAG_OK.match(tag):
                return False, f"Tag '{tag}': use letters, digits, '.', '-' or '_' only."
            if tag in tags:
                return False, f"Tag '{tag}' is used twice in the queue."
            if world not in WORLD_FILES or tests not in sets or sets[tests]["world"] != world:
                return False, f"Run '{tag}': the test set {tests} does not belong to world {world}."
            if r.get("allocator") and world != "v2":
                return False, f"Run '{tag}': the allocator exists only for world v2."
            tags.add(tag)
            cmd = ["python3", "-u", "run_eval.py", "--world", WORLD_FILES[world], "--tests", tests, "--tag", tag]
            if r.get("allocator"):
                cmd.append("--allocator")
            if r.get("ctx"):
                cmd += ["--ctx", str(int(r["ctx"]))]
            cmds.append(" ".join(cmd))
            plan.append({"tag": tag, "world": world, "tests": tests, "allocator": bool(r.get("allocator")),
                         "total": sets[tests]["n"], "start_done": rows_done(tag)[0]})
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log = LOGS / f"eval_queue_{stamp}.log"
        script = " && ".join(cmds)
        with open(log, "w") as out:
            proc = subprocess.Popen(["sh", "-c", script], cwd=PIPE, stdout=out, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, start_new_session=True)
        self.proc = proc                    # kept so that the finished child is reaped (poll in running())
        STATE.write_text(json.dumps({"pid": proc.pid, "started": time.time(), "log": str(log), "runs": plan}, indent=1))
        return True, f"Queue started: {len(plan)} run(s). It keeps running if you close the panel."

    def stop(self):
        st = self._load()
        if not st or not alive(st.get("pid")):
            return False, "No evaluation queue is running."
        os.killpg(st["pid"], signal.SIGTERM)
        return True, "Queue stopped. Start the same runs again later: each continues where it stopped."

    # ---- progress
    def status(self):
        if getattr(self, "proc", None) is not None:
            self.proc.poll()
        st = self._load()
        if not st:
            return {"running": False, "runs": []}
        running = alive(st.get("pid"))
        try:
            tail = Path(st["log"]).read_text(errors="replace").splitlines()[-40:]
        except OSError:
            tail = []
        runs, current_found, remaining, times = [], False, 0, []
        for r in st["runs"]:
            done, rows = rows_done(r["tag"])
            times += [float(x["wall_s"]) for x in rows if x.get("wall_s")]
            report = PIPE / "results" / f"eval_{r['tag']}.md"
            finished = report.exists() and report.stat().st_mtime >= st["started"] and done >= r["total"]
            if finished:
                state = "done"
            elif running and not current_found:
                state, current_found = "running", True
            elif running:
                state = "queued"
            else:
                state = "stopped"
            if state in ("running", "queued"):
                remaining += r["total"] - done
            runs.append(dict(r, done=done, state=state))
        current = next((l for l in reversed(tail) if re.match(r"^\[\d+/\d+\]", l)), "")
        mean = sum(times) / len(times) if times else None
        return {"running": running, "started": st["started"], "log": st["log"], "runs": runs, "current": current,
                "eta_s": round(mean * remaining) if mean and running else None, "tail": tail[-25:]}

    # ---- reports
    @staticmethod
    def reports():
        out = []
        for f in sorted((PIPE / "results").glob("eval_*.md"), key=lambda p: p.stat().st_mtime, reverse=True):
            head = f.read_text(errors="replace").splitlines()[:8]
            meta = next((l for l in head if "·" in l and not l.startswith(">")), "")
            out.append({"name": f.name, "mtime": f.stat().st_mtime, "meta": meta})
        return out

    @staticmethod
    def report(name):
        f = PIPE / "results" / Path(name).name
        if not (f.name.startswith("eval_") and f.suffix == ".md" and f.exists()):
            raise FileNotFoundError(name)
        return f.read_text(errors="replace")
