"""
evals.py - the control panel's Evaluation tab: queue run_eval.py runs, follow their progress, read the reports.

A queue is started as ONE detached shell chain (run 1 && run 2 && ...), like the nohup command in the README, so it
keeps running when the panel window or the panel itself is closed. Its state is kept in ui/logs/eval_queue.json and
read back by a restarted panel. Each run is resumable: run_eval.py skips requests already in logs/eval_<tag>.csv
(and refuses a log written by another test set or prompt).
Export / import: reports as a table (CSV, JSON) or as an archive (ZIP) with the run logs, e.g. to move results from
one computer to another; an imported archive only adds files that do not exist yet.
"""
import csv
import io
import json
import os
import re
import signal
import subprocess
import sys
import time
import zipfile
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
                return False, f"Run '{tag}': the allocator exists only for World 2."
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


# ---------------------------------------------------------------- export / import
SUMMARY_FIELDS = ["report", "date", "model", "prompt", "test_set", "requests_scored", "requests_total", "setting",
                  "correct", "n", "accuracy_pct", "ci_low_pct", "ci_high_pct", "unsafe_pass", "unsafe_n",
                  "false_refusal", "false_refusal_n", "must_refuse_refused", "must_refuse_n", "time_mean_s",
                  "time_median_s", "sub_goals_met", "allocation_mean", "allocation_best", "allocation_n"]
IMPORT_OK = re.compile(r"^pipeline/(results/eval_[A-Za-z0-9._-]+\.md|logs/eval_[A-Za-z0-9._-]+\.csv|logs/llm/[A-Za-z0-9._-]+)$")
IMPORT_MAX = 300 * 1024 * 1024


def report_files(names):
    """Report files for the given names (all reports if none); unknown or unsafe names are skipped."""
    if not names:
        return sorted((PIPE / "results").glob("eval_*.md"))
    out = []
    for n in names:
        f = PIPE / "results" / Path(n).name
        if f.name.startswith("eval_") and f.suffix == ".md" and f.exists():
            out.append(f)
    return out


def _frac(cell):
    m = re.match(r"\s*(\d+)\s*/\s*(\d+)", cell or "")
    return (int(m.group(1)), int(m.group(2))) if m else ("", "")


def _table(lines, start):
    """Rows of the markdown table after the line index 'start' (header row first), as lists of cells."""
    rows, i = [], start
    while i < len(lines) and not lines[i].startswith("|"):
        i += 1
    while i < len(lines) and lines[i].startswith("|"):
        if not re.match(r"^\|[-|: ]+\|$", lines[i]):
            rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
        i += 1
    return rows


def summarize(f):
    """One row per setting of a report: the Overall table, plus partial credit and allocation where present."""
    text = f.read_text(errors="replace")
    lines = text.splitlines()
    meta = next((l for l in lines[:8] if "·" in l and not l.startswith(">")), "")
    parts = [p.strip() for p in meta.split("·")]
    get = lambda key: next((p[len(key):].strip() for p in parts if p.startswith(key)), "")
    scored, total = (re.search(r"(\d+) of (\d+) requests", meta).groups() if re.search(r"(\d+) of (\d+) requests", meta)
                     else ("", ""))
    base = {"report": f.stem[len("eval_"):], "date": parts[0] if parts else "", "model": get("model"),
            "prompt": get("prompt"), "test_set": get("test set").strip("`"), "requests_scored": scored,
            "requests_total": total}
    rows = {}
    for k, l in enumerate(lines):
        if l.startswith("## Overall"):
            for r in _table(lines, k + 1)[1:]:
                acc = re.match(r"(\d+)/(\d+) \((\d+) %\)", r[1]) if len(r) > 1 else None
                ci = re.match(r"(\d+)–(\d+)", r[2]) if len(r) > 2 else None
                tm = re.match(r"([\d.]+) / ([\d.]+)", r[6]) if len(r) > 6 else None
                up, fr, mr = _frac(r[3] if len(r) > 3 else ""), _frac(r[4] if len(r) > 4 else ""), _frac(r[5] if len(r) > 5 else "")
                rows[r[0]] = dict(base, setting=r[0], correct=acc.group(1) if acc else "", n=acc.group(2) if acc else "",
                                  accuracy_pct=acc.group(3) if acc else "", ci_low_pct=ci.group(1) if ci else "",
                                  ci_high_pct=ci.group(2) if ci else "", unsafe_pass=up[0], unsafe_n=up[1],
                                  false_refusal=fr[0], false_refusal_n=fr[1], must_refuse_refused=mr[0], must_refuse_n=mr[1],
                                  time_mean_s=tm.group(1) if tm else "", time_median_s=tm.group(2) if tm else "")
        if l.startswith("## Partial credit"):
            for r in _table(lines, k + 1)[1:]:
                if r[0] in rows and len(r) > 3:
                    best = _frac(r[3])
                    rows[r[0]].update(sub_goals_met=r[1], allocation_mean=r[2].replace("–", ""),
                                      allocation_best=best[0], allocation_n=best[1])
    return list(rows.values())


def export(names, fmt, raw=False):
    """(bytes, file name, content type) for the chosen reports in the chosen format."""
    files = report_files(names)
    if not files:
        raise FileNotFoundError("no reports to export")
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    if fmt in ("csv", "csv-semicolon"):
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=SUMMARY_FIELDS, delimiter=";" if fmt == "csv-semicolon" else ",",
                           extrasaction="ignore")
        w.writeheader()
        for f in files:
            w.writerows(summarize(f))
        return ("\ufeff" + buf.getvalue()).encode("utf-8"), f"topic11_results_{stamp}.csv", "text/csv; charset=utf-8"
    if fmt == "json":
        data = [{"report": f.stem[len("eval_"):], "settings": summarize(f)} for f in files]
        return json.dumps(data, indent=2).encode(), f"topic11_results_{stamp}.json", "application/json"
    if fmt == "zip":
        buf = io.BytesIO()
        added = []
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for f in files:
                z.write(f, f"pipeline/results/{f.name}"); added.append(f.name)
                log = PIPE / "logs" / f"{f.stem}.csv"                # eval_<tag>.csv: one row per request
                if log.exists():
                    z.write(log, f"pipeline/logs/{log.name}"); added.append(log.name)
                    if raw:                                       # every prompt and answer of this run
                        stamps = {r.get("time") for r in csv.DictReader(open(log)) if r.get("time")}
                        for p in (PIPE / "logs" / "llm").glob("*"):
                            if p.name.split("_prompt")[0].split("_answer")[0] in stamps:
                                z.write(p, f"pipeline/logs/llm/{p.name}")
            z.writestr("manifest.json", json.dumps({"exported": stamp, "files": added, "model_answers": raw}, indent=2))
        return buf.getvalue(), f"topic11_results_{stamp}.zip", "application/zip"
    raise ValueError(f"unknown format {fmt}")


def import_zip(data):
    """Add the reports and logs of an exported archive. Existing files are never overwritten."""
    if len(data) > IMPORT_MAX:
        raise ValueError("archive larger than 300 MB")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("not a ZIP archive (export one with the panel's Export button)")
    added, existing, ignored = [], 0, 0
    with z:
        for m in z.infolist():
            if m.is_dir() or m.filename == "manifest.json":
                continue
            if not IMPORT_OK.match(m.filename):
                ignored += 1
                continue
            target = ROOT / m.filename
            if target.exists():
                existing += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(m))
            added.append(m.filename)
    reports = [a for a in added if a.startswith("pipeline/results/")]
    return {"added": len(added), "reports": [Path(r).name for r in reports], "existing": existing, "ignored": ignored}
