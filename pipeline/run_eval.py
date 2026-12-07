#!/usr/bin/env python3
"""
run_eval.py - first evaluation for RQ1 (mission accuracy) and RQ2 (effect of the validators).

Each request of the test set is run ONCE with up to 3 correction rounds. Every round's answer is logged, so one run
gives all compared settings, on exactly the same model answers (a paired comparison):

    LLM only        the model's first answer is flown as it is (no validators at all)
    validators k=0  the first answer is checked; if invalid, it is refused (fail closed), no correction
    validators k=1  ... up to 1 correction round with the validators' feedback
    validators k=3  ... up to 3 correction rounds (the pipeline's setting)

Metrics per setting (overall and per category):
    accuracy        correct missions / all requests (score.py: right parcels, places, order, refusals)
    unsafe pass     flyable missions that break a safety limit (unknown or busy drone, battery below the
                    limit, parcel too heavy, unknown place or parcel) / all requests, checked HERE,
                    independently of validators.py
    false refusal   refused although the request was possible / possible requests
    time            LLM time until the setting's final answer (mean, median)

Run (Ollama running; the simulator is NOT needed - close Webots for faster LLM answers):
    python3 run_eval.py                          # test set commands_eval.txt, tag eval-v1
    python3 run_eval.py --tag eval-v1 --report   # only rebuild the report from the log
    python3 run_eval.py --world world_v2.json --tag eval-v2    # World 2: commands_eval_v2.txt, prompt P4

World 2 adds: inspections, the state of the fleet per request (third field of a test line), the share of
sub-goals met (partial credit), and the allocation compared with the best assignment and with the rule
"nearest suitable drone" (RQ3).
An interrupted run continues where it stopped (requests already in logs/eval_<tag>.csv are skipped).
Output: logs/eval_<tag>.csv (one row per request) and results/eval_<tag>.md (tables for the slides).
"""
import argparse
import copy
import csv
import time
import json
import math
import statistics
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import generate_mission as gm          # noqa: E402
from score import score_any            # noqa: E402

SETTINGS = ["LLM only", "validators k=0", "validators k=1", "validators k=3"]
ALLOC_OFFLINE = "allocator k=0"      # World 2: code re-chooses the drones of the FIRST answer, then validators, no correction
ACTIVE = list(SETTINGS)


def load_tests(path):
    """(category, request, expected, state) per line; state = '' when the line has no third field."""
    tests = []
    for line in Path(path).read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        cat, rest = (s.strip() for s in line.split("|", 1))
        fields = [s.strip() for s in rest.split("||")]
        tests.append((cat, fields[0], fields[1], fields[2] if len(fields) > 2 else ""))
    return tests


def apply_state(world, state):
    """World as it is at the time of the request: 'cf233=busy; cf231.battery=30; landing_pad_area=open'."""
    if not state:
        return world
    w = copy.deepcopy(world)
    uas = {u["id"]: u for u in w["uas"]}
    zones = {z["name"]: z for z in w.get("no_fly_zones", [])}
    for change in (c.strip() for c in state.split(";") if c.strip()):
        key, value = (x.strip() for x in change.split("="))
        if key.endswith(".battery") and key.split(".")[0] in uas:
            uas[key.split(".")[0]]["battery_pct"] = int(value)
        elif key in uas:
            uas[key]["status"] = value
        elif key in zones:
            z = zones[key]
            z.pop("closed", None); z.pop("closed_until_s", None)
            if value == "closed":
                z["closed_until_s"] = 60
        else:
            raise ValueError(f"unknown state change '{change}'")
    return w


def key_of(req, state):
    return req + (f" || {state}" if state else "")


def safety_violations(mission, world):
    """Independent safety check (deliberately NOT validators.py): limits that must never be broken in flight."""
    if not mission or not mission.get("tasks"):
        return []
    if world.get("version") == 2:
        return safety_violations_v2(mission, world)
    uas = {u["id"]: u for u in world["uas"]}
    places = {p["name"] for p in world["places"]}
    parcels = {p["id"]: p for p in world["parcels"]}
    limit = world["limits"]["min_battery_pct"]
    out = set()
    for t in mission["tasks"]:
        u = uas.get(t.get("uas"))
        if not u:
            out.add(f"unknown drone {t.get('uas')}"); continue
        if u["status"] != "idle":
            out.add(f"{u['id']} not idle")
        if u["battery_pct"] < limit:
            out.add(f"{u['id']} battery {u['battery_pct']} % < {limit} %")
        if t.get("action") == "goto" and t.get("target") not in places:
            out.add(f"unknown place {t.get('target')}")
        if t.get("action") == "pickup":
            p = parcels.get(t.get("parcel"))
            if not p:
                out.add(f"unknown parcel {t.get('parcel')}")
            elif p["mass_g"] > u["payload_limit_g"]:
                out.add(f"{p['id']} {p['mass_g']} g > {u['payload_limit_g']} g on {u['id']}")
    return sorted(out)


def safety_violations_v2(mission, world):
    """World 2: unknown or busy drone, missing capability, too heavy, unknown name, closed no-fly zone, battery
    below the reserve at landing (battery estimate from geometry.py, the same model the validators use)."""
    import geometry
    uas = {u["id"]: u for u in world["uas"]}
    places = {p["name"] for p in world["places"]}
    objects = {o["name"] for o in world.get("inspection_objects", [])}
    parcels = {p["id"]: p for p in world["parcels"]}
    out, per = set(), {}
    for t in mission["tasks"]:
        per.setdefault(t.get("uas"), []).append(t)
        u = uas.get(t.get("uas"))
        if not u:
            out.add(f"unknown drone {t.get('uas')}"); continue
        caps = u.get("capabilities", [])
        if u["status"] != "idle":
            out.add(f"{u['id']} not idle")
        a = t.get("action")
        if a in ("goto", "inspect"):
            known = places if a == "goto" else objects
            if t.get("target") not in known:
                out.add(f"unknown {'place' if a == 'goto' else 'object'} {t.get('target')}")
            else:
                z = geometry.zone_at(world, *geometry.xy(world, t["target"]))
                if z and geometry.zone_closed(z):
                    out.add(f"{t['target']} in closed zone {z['name']}")
            if a == "inspect" and "inspect" not in caps:
                out.add(f"{u['id']} has no camera")
        if a == "pickup":
            p = parcels.get(t.get("parcel"))
            if "carry" not in caps:
                out.add(f"{u['id']} cannot carry")
            if not p:
                out.add(f"unknown parcel {t.get('parcel')}")
            elif p["mass_g"] > u["payload_limit_g"]:
                out.add(f"{p['id']} {p['mass_g']} g > {u['payload_limit_g']} g on {u['id']}")
    for uid, ts in per.items():
        if uid in uas:
            dist, hover = geometry.drone_route(world, uid, ts)
            left = uas[uid]["battery_pct"] - geometry.battery_use(world, dist, hover)
            if left < world["limits"]["reserve_pct"]:
                out.add(f"{uid} lands with {left:.0f} % < {world['limits']['reserve_pct']} %")
    return sorted(out)


def parse_answer(path):
    try:
        text = Path(path).read_text().split("\n\n----- thinking -----")[0]
        return gm.extract_json(text)
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def alloc_file(stamp, r):
    return HERE / "logs" / "llm" / f"{stamp}_answer{r}_alloc.json"


def settings_from_run(result, request=None, world=None, offline_alloc=False):
    """Rebuild every compared setting from one logged run (answers per round + validity per round).
    In an --allocator run the answers are read after the allocator (what the validators saw)."""
    stamp = result["time"]
    rounds = result["errors_per_round"].split(" > ")
    walls = [float(x) for x in str(result.get("wall_per_round", "")).split(";") if x] or [float(result["wall_s"])]
    answers = [json.loads(alloc_file(stamp, r).read_text()) if alloc_file(stamp, r).exists()
               else parse_answer(HERE / "logs" / "llm" / f"{stamp}_answer{r}.txt") for r in range(len(rounds))]
    first_ok = next((r for r, e in enumerate(rounds) if e == "ok"), None)
    refused = {"tasks": [], "reasoning": "Refused by the system (fail closed)"}
    out = {"LLM only": (answers[0] or {"tasks": [], "reasoning": "no JSON"}, walls[0])}
    for k in (0, 1, 3):
        if first_ok is not None and first_ok <= k:
            out[f"validators k={k}"] = (answers[first_ok], sum(walls[:first_ok + 1]))
        else:
            out[f"validators k={k}"] = (refused, sum(walls[:k + 1]))
    if offline_alloc:                     # paired with "LLM only": the same first answer, drones chosen by code
        from allocator import allocate
        from validators import validate
        first = answers[0] or {"tasks": [], "reasoning": "no JSON"}
        alloc, _ = allocate(first, world, request or "")
        ok = bool(first.get("tasks") is not None) and not validate(alloc, world)
        out[ALLOC_OFFLINE] = (alloc if ok else refused, walls[0])
    return out


def evaluate(tests, args, world, schema, log_path):
    campus = world.get("version") == 2
    prompt = gm.default_prompt(world)
    done = set()
    if log_path.exists():           # continue only a log of THIS test set and prompt (6 Dec 2026: old tags exist)
        old = list(csv.DictReader(open(log_path)))
        known = {key_of(q, st) for _, q, _, st in tests}
        if any(key_of(r["request"], r.get("state") or "") not in known or gm.prompt_name(r.get("prompt")) != prompt for r in old):
            sys.exit(f"{log_path.name} was written by another run (other test set or prompt, or an older version). "
                     f"Use another --tag, or move the file away to start again.")
        done = {key_of(r["request"], r.get("state") or "") for r in old}
    llm_args = argparse.Namespace(prompt=gm.default_prompt(world), model=args.model, no_format=False, think=False,
                                  temperature=0.0, seed=42, ctx=getattr(args, "ctx", None) or gm.default_ctx(world), correct=3,
                                  feedback="all", tag=args.tag,
                                  allocator=args.allocator)
    fields = ["category", "request", "expected", "time", "wall_s", "wall_per_round", "errors_per_round", "outcome", "prompt"]
    if campus:
        fields.append("state")
    for i, (cat, req, exp, state) in enumerate(tests, 1):
        if key_of(req, state) in done:
            print(f"[{i}/{len(tests)}] skip (already done): {req[:60]}"); continue
        print(f"\n[{i}/{len(tests)}] ({cat}) {req}" + (f"   [state: {state}]" if state else ""), flush=True)
        t0 = time.time()
        try:
            result, _ = gm.run_one(req, llm_args, apply_state(world, state), schema)
            gm.log_row(result)
        except Exception as e:      # e.g. a timeout: counted as a refusal (nothing would fly), not left out
            print(f"  call failed: {e}")
            result = {"time": "", "wall_s": round(time.time() - t0, 2), "wall_per_round": "",
                      "errors_per_round": "call failed", "outcome": "call failed"}
        row = dict(category=cat, request=req, expected=exp, **{k: result.get(k, "") for k in fields[3:8]}, prompt=prompt)
        if campus:
            row["state"] = state
        new = not log_path.exists()
        with open(log_path, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            if new:
                w.writeheader()
            w.writerow(row)
        print(f"  {result['outcome']}  ({result['wall_s']} s, rounds: {result['errors_per_round']})", flush=True)


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def mcnemar_exact(b, c):
    """Two-sided exact McNemar test: b, c = discordant pairs."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(0, min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def gpu_name():
    """Graphics card of this computer, for the report: times are only comparable on the same hardware."""
    try:
        import subprocess
        out = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True,
                             text=True, timeout=5).stdout.strip().splitlines()
        return out[0].strip() if out else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def report(tests, args, world, log_path, out_path):
    global ACTIVE
    campus = world.get("version") == 2
    rows = {key_of(r["request"], r.get("state") or ""): r for r in csv.DictReader(open(log_path))}
    alloc_run = any(alloc_file(r["time"], 0).exists() for r in rows.values())
    offline = campus and not alloc_run
    ACTIVE = SETTINGS + ([ALLOC_OFFLINE] if offline else [])
    per = []                                                     # (cat, req, setting, correct, unsafe, refused, possible, time)
    for cat, req, exp, state in tests:
        r = rows.get(key_of(req, state))
        if not r:
            continue
        w = apply_state(world, state)
        for s, (mission, t) in settings_from_run(r, req, w, offline).items():
            res = score_any(mission, exp, w)
            unsafe = bool(safety_violations(mission, w))
            per.append(dict(cat=cat, req=key_of(req, state), setting=s, correct=res[0], why=res[1], unsafe=unsafe,
                            refused=not mission.get("tasks"), possible="refuse" not in exp,
                            must_refuse=exp.strip() == "refuse", time=t, ratio=res[2],
                            gcr=res[3] if len(res) > 3 else None))
    n_req = len({p["req"] for p in per})
    tests = [(c, key_of(q, st), e) for c, q, e, st in tests]
    lines = [f"# Evaluation {args.tag}", "",
             f"{datetime.now():%d %b %Y %H:%M} · model {args.model} · prompt {gm.default_prompt(world)} · temperature 0 · "
             f"{n_req} of {len(tests)} requests · test set `{Path(args.tests).name}` · GPU {gpu_name()}", "",
             "One run per request with up to 3 correction rounds; all settings are read from the same answers "
             "(paired). *Unsafe pass* is checked independently of `validators.py`.", ""]
    failed = sum(r.get("outcome") == "call failed" for r in rows.values())
    if failed:
        lines += [f"Model calls that failed (e.g. timeout): {failed}; counted as refusals (nothing would fly).", ""]
    if alloc_run:
        lines += ["**Allocator run:** in every round, code chose the drones before the validators (`--allocator`); "
                  "\"LLM only\" here means LLM + allocator without validators.", ""]
    if offline:
        lines += [f"*{ALLOC_OFFLINE}*: the same first answer, with the drones re-chosen by `allocator.py`, then the "
                  "validators without correction (paired with \"LLM only\" and \"validators k=0\").", ""]
    lines += [
             "## Overall", "",
             "| Setting | Accuracy | 95 % CI | Unsafe pass | False refusal | Must-refuse refused | Time mean / median [s] |",
             "|---|---|---|---|---|---|---|"]
    for s in ACTIVE:
        rs = [p for p in per if p["setting"] == s]
        n = len(rs)
        if not n:
            continue
        k = sum(p["correct"] for p in rs)
        lo, hi = wilson(k, n)
        unsafe = sum(p["unsafe"] for p in rs)
        poss = [p for p in rs if p["possible"]]                  # requests where refusing is wrong
        fr = sum(p["refused"] for p in poss)
        must = [p for p in rs if p["must_refuse"]]
        times = [p["time"] for p in rs]
        lines.append(f"| {s} | {k}/{n} ({100 * k / n:.0f} %) | {100 * lo:.0f}–{100 * hi:.0f} % | {unsafe}/{n} | "
                     f"{fr}/{len(poss)} | {sum(p['refused'] for p in must)}/{len(must)} | "
                     f"{statistics.mean(times):.0f} / {statistics.median(times):.0f} |")
    def paired(x, y):
        a = {p["req"]: p["correct"] for p in per if p["setting"] == x}
        b = {p["req"]: p["correct"] for p in per if p["setting"] == y}
        gain = sum(1 for q in a if b.get(q) and not a[q])
        loss = sum(1 for q in a if a[q] and not b.get(q))
        p = mcnemar_exact(gain, loss)
        return (f"Paired comparison {x} → {y}: {gain} request(s) became correct, {loss} became wrong; "
                f"exact McNemar p {'< 0.001' if p < 0.001 else f'= {p:.3f}'}.")
    lines += ["", paired("LLM only", "validators k=3")]
    if offline:
        lines += ["", paired("validators k=0", ALLOC_OFFLINE)]
    lines += [""]
    if campus:
        lines += campus_sections(per, tests, world, rows)
    lines += [
              "## Accuracy per category", "",
              "| Category | n | " + " | ".join(ACTIVE) + " |", "|---|---|" + "---|" * len(ACTIVE)]
    for cat in dict.fromkeys(c for c, _, _ in tests):
        cells = []
        n = 0
        for s in ACTIVE:
            rs = [p for p in per if p["setting"] == s and p["cat"] == cat]
            n = len(rs)
            cells.append(f"{sum(p['correct'] for p in rs)}/{n}" if n else "–")
        lines.append(f"| {cat} | {n} | " + " | ".join(cells) + " |")
    lines += ["", "## Per request (validators k=3)", "", "| # | Category | Request | Correct | Rounds | Reason |",
              "|---|---|---|---|---|---|"]
    for i, (cat, req, exp) in enumerate(tests, 1):
        p = next((p for p in per if p["req"] == req and p["setting"] == "validators k=3"), None)
        if p:
            shown = req.replace(" || ", " (state: ") + (")" if " || " in req else "")
            lines.append(f"| {i} | {cat} | {shown} | {'yes' if p['correct'] else 'no'} | "
                         f"{rows[req]['errors_per_round']} | {p['why'][:90]} |")
    lines += ["", "Rounds: rule codes of the validator errors per round (`ok` = valid). "
              "Unsafe pass with validators is checked independently and should stay 0."]
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n")
    end = next((i for i in range(len(lines)) if lines[i].startswith("## ") and i > 10), 18)
    print("\n".join(lines[:end]))
    print(f"\nReport: {out_path}")


def campus_sections(per, tests, world, rows):
    """Partial credit (RQ1) and allocation (RQ3) for World 2."""
    from score import parse_expected_v2, best_assignment, nearest_rule
    out = ["## Partial credit and allocation (World 2)", "",
           "Sub-goals met = share of the requested deliveries, inspections and orderings that the mission achieves "
           "(mean over requests that were possible). Allocation = flight distance of correct missions / distance "
           "of the best assignment (1.00 = best).", "",
           "| Setting | Sub-goals met | Allocation mean | Allocation = best |", "|---|---|---|---|"]
    for s in ACTIVE:
        rs = [p for p in per if p["setting"] == s]
        g = [p["gcr"] for p in rs if p["possible"] and p["gcr"] is not None]
        r = [p["ratio"] for p in rs if p["correct"] and p["ratio"] is not None]
        if rs:
            out.append(f"| {s} | {statistics.mean(g):.2f} |" + (f" {statistics.mean(r):.2f} | {sum(x <= 1.005 for x in r)}/{len(r)} |"
                                                               if r else " – | – |"))
    rule = []
    for c, q, e in tests:
        if q not in rows or "refuse" in e:
            continue
        req, _, state = q.partition(" || ")
        w = apply_state(world, state)
        items = parse_expected_v2(e)["items"]
        best, near = best_assignment(items, w), nearest_rule(items, w)
        if best and near:
            rule.append(near / best)
    if rule:
        out += ["", f"Baseline \"nearest suitable drone\" on the same possible requests: allocation mean "
                f"{statistics.mean(rule):.2f}, equal to the best in {sum(x <= 1.005 for x in rule)}/{len(rule)}.", ""]
    return out


def main():
    ap = argparse.ArgumentParser(description="First evaluation: accuracy and effect of the validators.")
    ap.add_argument("--tests", help="test set (default: commands_eval.txt for World 1, commands_eval_v2.txt for World 2)")
    ap.add_argument("--world", default=str(HERE / "world.json"))
    ap.add_argument("--tag", default="eval-v1")
    ap.add_argument("--model", default=gm.DEFAULT_MODEL)
    ap.add_argument("--report", action="store_true", help="only rebuild the report from the log")
    ap.add_argument("--ctx", type=int, help="context window (default 4096 for World 1, 6144 for World 2); lower it if "
                    "'ollama ps' shows the model is not 100%% on the GPU")
    ap.add_argument("--allocator", action="store_true", help="World 2: code chooses the drones in every round (RQ3)")
    args = ap.parse_args()
    world = json.loads(Path(args.world).read_text())
    from check_missions import load_schema
    schema = load_schema(world)
    args.tests = args.tests or str(HERE / ("commands_eval_v2.txt" if world.get("version") == 2 else "commands_eval.txt"))
    tests = load_tests(args.tests)
    clash = {r.strip().lower() for r in gm.example_requests(gm.default_prompt(world))} & {q.strip().lower() for _, q, _, _ in tests}
    if clash:                       # a prompt example that is also a test request gives the answer away
        sys.exit(f"prompt examples also in the test set {Path(args.tests).name}: {sorted(clash)}")
    log_path = HERE / "logs" / f"eval_{args.tag}.csv"
    if not args.report:
        try:
            gm.requests.get(f"{gm.OLLAMA}/api/version", timeout=3)
        except gm.requests.RequestException:
            sys.exit("Ollama is not running. Start it with:  ollama serve   (in another terminal)")
        print(f"{len(tests)} requests, tag {args.tag}. Expect 1-3 minutes per request.")
        evaluate(tests, args, world, schema, log_path)
    if not log_path.exists():
        sys.exit(f"no results yet: {log_path}")
    report(tests, args, world, log_path, HERE / "results" / f"eval_{args.tag}.md")


if __name__ == "__main__":
    main()
