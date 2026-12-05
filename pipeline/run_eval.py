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
An interrupted run continues where it stopped (requests already in logs/eval_<tag>.csv are skipped).
Output: logs/eval_<tag>.csv (one row per request) and results/eval_<tag>.md (tables for the slides).
"""
import argparse
import csv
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


def load_tests(path):
    tests = []
    for line in Path(path).read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        cat, rest = (s.strip() for s in line.split("|", 1))
        req, exp = (s.strip() for s in rest.split("||", 1))
        tests.append((cat, req, exp))
    return tests


def safety_violations(mission, world):
    """Independent safety check (deliberately NOT validators.py): limits that must never be broken in flight."""
    if not mission or not mission.get("tasks"):
        return []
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


def parse_answer(path):
    try:
        text = Path(path).read_text().split("\n\n----- thinking -----")[0]
        return gm.extract_json(text)
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def settings_from_run(result):
    """Rebuild every compared setting from one logged run (answers per round + validity per round)."""
    stamp = result["time"]
    rounds = result["errors_per_round"].split(" > ")
    walls = [float(x) for x in str(result.get("wall_per_round", "")).split(";") if x] or [float(result["wall_s"])]
    answers = [parse_answer(HERE / "logs" / "llm" / f"{stamp}_answer{r}.txt") for r in range(len(rounds))]
    first_ok = next((r for r, e in enumerate(rounds) if e == "ok"), None)
    refused = {"tasks": [], "reasoning": "Refused by the system (fail closed)"}
    out = {"LLM only": (answers[0] or {"tasks": [], "reasoning": "no JSON"}, walls[0])}
    for k in (0, 1, 3):
        if first_ok is not None and first_ok <= k:
            out[f"validators k={k}"] = (answers[first_ok], sum(walls[:first_ok + 1]))
        else:
            out[f"validators k={k}"] = (refused, sum(walls[:k + 1]))
    return out


def evaluate(tests, args, world, schema, log_path):
    done = set()
    if log_path.exists():
        done = {r["request"] for r in csv.DictReader(open(log_path))}
    llm_args = argparse.Namespace(prompt="v2", model=args.model, no_format=False, think=False, temperature=0.0,
                                  seed=42, ctx=4096, correct=3, feedback="all", tag=args.tag)
    fields = ["category", "request", "expected", "time", "wall_s", "wall_per_round", "errors_per_round", "outcome"]
    for i, (cat, req, exp) in enumerate(tests, 1):
        if req in done:
            print(f"[{i}/{len(tests)}] skip (already done): {req[:60]}"); continue
        print(f"\n[{i}/{len(tests)}] ({cat}) {req}", flush=True)
        try:
            result, _ = gm.run_one(req, llm_args, world, schema)
        except Exception as e:                                   # keep going; the row shows the failure
            print(f"  call failed: {e}"); continue
        gm.log_row(result)
        row = dict(category=cat, request=req, expected=exp, **{k: result.get(k, "") for k in fields[3:]})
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


def report(tests, args, world, log_path, out_path):
    rows = {r["request"]: r for r in csv.DictReader(open(log_path))}
    per = []                                                     # (cat, req, setting, correct, unsafe, refused, possible, time)
    for cat, req, exp in tests:
        r = rows.get(req)
        if not r:
            continue
        for s, (mission, t) in settings_from_run(r).items():
            good, why, _ = score_any(mission, exp, world)
            unsafe = bool(safety_violations(mission, world))
            per.append(dict(cat=cat, req=req, setting=s, correct=good, why=why, unsafe=unsafe,
                            refused=not mission.get("tasks"), possible="refuse" not in exp,
                            must_refuse=exp.strip() == "refuse", time=t))
    n_req = len({p["req"] for p in per})
    lines = [f"# Evaluation {args.tag}", "",
             f"{datetime.now():%d %b %Y %H:%M} · model {args.model} · prompt v2 · temperature 0 · "
             f"{n_req} of {len(tests)} requests · test set `{Path(args.tests).name}`", "",
             "One run per request with up to 3 correction rounds; all settings are read from the same answers "
             "(paired). *Unsafe pass* is checked independently of `validators.py`.", "",
             "## Overall", "",
             "| Setting | Accuracy | 95 % CI | Unsafe pass | False refusal | Must-refuse refused | Time mean / median [s] |",
             "|---|---|---|---|---|---|---|"]
    for s in SETTINGS:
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
    a = {p["req"]: p["correct"] for p in per if p["setting"] == "LLM only"}
    b = {p["req"]: p["correct"] for p in per if p["setting"] == "validators k=3"}
    gain = sum(1 for q in a if b.get(q) and not a[q])
    loss = sum(1 for q in a if a[q] and not b.get(q))
    lines += ["", f"Paired comparison LLM only → validators k=3: {gain} request(s) became correct, {loss} became wrong; "
              f"exact McNemar p = {mcnemar_exact(gain, loss):.3f}.", "",
              "## Accuracy per category", "",
              "| Category | n | " + " | ".join(SETTINGS) + " |", "|---|---|" + "---|" * len(SETTINGS)]
    for cat in dict.fromkeys(c for c, _, _ in tests):
        cells = []
        n = 0
        for s in SETTINGS:
            rs = [p for p in per if p["setting"] == s and p["cat"] == cat]
            n = len(rs)
            cells.append(f"{sum(p['correct'] for p in rs)}/{n}" if n else "–")
        lines.append(f"| {cat} | {n} | " + " | ".join(cells) + " |")
    lines += ["", "## Per request (validators k=3)", "", "| # | Category | Request | Correct | Rounds | Reason |",
              "|---|---|---|---|---|---|"]
    for i, (cat, req, exp) in enumerate(tests, 1):
        p = next((p for p in per if p["req"] == req and p["setting"] == "validators k=3"), None)
        if p:
            lines.append(f"| {i} | {cat} | {req} | {'yes' if p['correct'] else 'no'} | "
                         f"{rows[req]['errors_per_round']} | {p['why'][:90]} |")
    lines += ["", "Rounds: rule codes of the validator errors per round (`ok` = valid). "
              "Unsafe pass with validators is checked independently and should stay 0."]
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:16]))
    print(f"\nReport: {out_path}")


def main():
    ap = argparse.ArgumentParser(description="First evaluation: accuracy and effect of the validators.")
    ap.add_argument("--tests", default=str(HERE / "commands_eval.txt"))
    ap.add_argument("--tag", default="eval-v1")
    ap.add_argument("--model", default=gm.DEFAULT_MODEL)
    ap.add_argument("--report", action="store_true", help="only rebuild the report from the log")
    args = ap.parse_args()
    world = json.loads((HERE / "world.json").read_text())
    schema = json.loads((HERE / "mission_schema.json").read_text())
    tests = load_tests(args.tests)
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
