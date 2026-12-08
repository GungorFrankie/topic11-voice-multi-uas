#!/usr/bin/env python3
"""Task 6 / RQ1: does speech input change the result? Spoken vs. typed requests, same requests, same session.

Recordings (made in the control panel, Speech tab, or with any recorder) are stored per test set and speaker:
    pipeline/speech/<set>/<speaker>/<NN>.webm      NN = number of the request in the test set (01, 02, ...)
    set = v1 (commands_eval.txt, World 1) · v2 (commands_eval_v2.txt) · v2-new (commands_eval_v2_new.txt)

    python3 speech_eval.py --set v1                 # all speakers of the set: transcribe, run both, report
    python3 speech_eval.py --set v1 --speaker ilke  # one speaker
    python3 speech_eval.py --set v1 --no-run        # only transcribe and measure the word error rate
    python3 speech_eval.py --set v1 --report        # only rebuild the report from the logs

Steps per speaker:
1. transcribe every recording with Whisper (speech.py) -> word error rate against the typed request,
2. write two test files with the same lines: the typed requests and the transcripts (category, expected outcome and
   fleet state unchanged), pipeline/speech/<set>/<speaker>/commands_typed.txt and commands_spoken.txt,
3. run run_eval.py on both (tags typed-<set>-<speaker> and spoken-<set>-<speaker>), so both are paired and come from
   the same model, prompt and session,
4. write results/speech_<set>.md: word error rate, correct missions typed vs. spoken, and every request that changed.
Recordings stay on the computer (pipeline/speech/ is not committed); only the report is.
"""
import argparse
import csv
import json
import statistics
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_eval as ev                     # noqa: E402
import speech                             # noqa: E402

SETS = {"v1": ("commands_eval.txt", "world.json"),
        "v2": ("commands_eval_v2.txt", "world_v2.json"),
        "v2-new": ("commands_eval_v2_new.txt", "world_v2.json")}
ROOT = HERE / "speech"


def recordings(set_name, speaker=None):
    """{speaker: {request number: audio file}}"""
    out = {}
    base = ROOT / set_name
    for d in sorted(p for p in base.glob("*") if p.is_dir()) if base.exists() else []:
        if speaker and d.name != speaker:
            continue
        files = {}
        for f in sorted(d.iterdir()):
            if f.suffix.lower() in speech.AUDIO_TYPES and f.stem.isdigit():
                files[int(f.stem)] = f
        if files:
            out[d.name] = files
    return out


def line(cat, req, exp, state):
    return f"{cat} | {req} || {exp}" + (f" || {state}" if state else "")


def transcribe_speaker(tr, tests, world, files, folder):
    """Transcripts of one speaker (cached in transcripts.json; a new recording is transcribed again)."""
    cache_path = folder / "transcripts.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    # a transcript is reused only for the same recording AND the same Whisper settings and world vocabulary
    settings = {"model": tr.model_name, "device": tr.device, "compute_type": tr.compute_type,
                "vocabulary": speech.vocabulary(world)}
    for n, f in files.items():
        key = str(n)
        c = cache.get(key, {})
        if c.get("file") == f.name and c.get("mtime") == f.stat().st_mtime and c.get("settings") == settings:
            continue
        if not 1 <= n <= len(tests):
            print(f"  {f.name}: no request {n} in this test set, skipped")
            continue
        cat, req, exp, state = tests[n - 1]
        r = tr.transcribe(f, ev.apply_state(world, state))
        r.update(file=f.name, mtime=f.stat().st_mtime, settings=settings, typed=req, **speech.wer(req, r["text"]))
        cache[key] = r
        print(f"  {n:02d}  WER {r['wer']:.2f}  {r['text']}")
        cache_path.write_text(json.dumps(cache, indent=1))
    return {int(k): v for k, v in cache.items() if int(k) in files}


def write_tests(tests, trans, folder):
    typed, spoken = [], []
    for n in sorted(trans):
        cat, req, exp, state = tests[n - 1]
        text = trans[n]["text"].replace("|", " ").strip()
        if not text:
            print(f"  {n:02d}: nothing was heard, left out")
            continue
        typed.append(line(cat, req, exp, state))
        spoken.append(line(cat, text, exp, state))
    head = "# written by speech_eval.py; same lines as the test set, only the request text differs\n"
    (folder / "commands_typed.txt").write_text(head + "\n".join(typed) + "\n")
    (folder / "commands_spoken.txt").write_text(head + "\n".join(spoken) + "\n")
    return len(typed)


def run(kind, set_name, speaker, world_file, folder, model):
    tag = f"{kind}-{set_name}-{speaker}"
    log = HERE / "logs" / f"eval_{tag}.csv"
    if log.exists():                      # new or re-recorded requests: keep the old log, start a fresh one
        now = {ev.key_of(q, st) for _, q, _, st in ev.load_tests(folder / f"commands_{kind}.txt")}
        if any(ev.key_of(r["request"], r.get("state") or "") not in now for r in csv.DictReader(open(log))):
            old = log.with_name(f"{log.stem}_old-{datetime.now():%Y%m%d_%H%M%S}.csv")
            log.rename(old)
            print(f"  the recordings changed: old log kept as {old.name}")
    cmd = [sys.executable, str(HERE / "run_eval.py"), "--tests", str(folder / f"commands_{kind}.txt"),
           "--world", str(HERE / world_file), "--tag", tag, "--model", model]
    print("  $ " + " ".join(cmd[1:]))
    subprocess.run(cmd, check=True)
    return tag


def outcomes(tag, tests_file, world):
    """{request number in the speaker's file (1-based): (LLM only correct, validators k=3 correct)}"""
    log = HERE / "logs" / f"eval_{tag}.csv"
    if not log.exists():
        return {}
    rows = {ev.key_of(r["request"], r.get("state") or ""): r for r in csv.DictReader(open(log))}
    out = {}
    for i, (cat, req, exp, state) in enumerate(ev.load_tests(tests_file), 1):
        r = rows.get(ev.key_of(req, state))
        if not r:
            continue
        w = ev.apply_state(world, state)
        s = ev.settings_from_run(r, req, w)
        out[i] = tuple(bool(ev.score_any(s[k][0], exp, w)[0]) for k in ("LLM only", "validators k=3"))
    return out


def report(set_name, tests, world, per_speaker, tr):
    L = [f"# Speech input – {set_name}", "",
         f"{datetime.now():%d %b %Y %H:%M} · {tr.model_name} on {tr.device} (faster-whisper) · test set "
         f"{SETS[set_name][0]} · requests spoken by each speaker vs. the same requests typed, same session", "",
         "## Overview", "",
         "| Speaker | Recordings | Mean WER | Requests with WER 0 | Correct, typed (k=3) | Correct, spoken (k=3) | Better / worse spoken | Transcription time (mean) |",
         "|---|---|---|---|---|---|---|---|"]
    detail = ["", "## Every request", "",
              "WER = word error rate: (substituted + left out + added words) / words of the typed request; "
              "case, punctuation and \"three\"/\"3\" are ignored. ✓ = correct mission with validators and ≤ 3 rounds.", "",
              "| Speaker | # | Category | Typed request | Whisper heard | WER | Typed | Spoken |", "|---|---|---|---|---|---|---|---|"]
    all_wer = []
    for spk, d in per_speaker.items():
        trans, typed_ok, spoken_ok = d["trans"], d["typed"], d["spoken"]
        order = [n for n in sorted(trans) if trans[n]["text"].strip()]
        wers = [trans[n]["wer"] for n in order]
        all_wer += wers
        pos = {n: i for i, n in enumerate(order, 1)}       # line number in the speaker's test files
        t_ok = [typed_ok.get(pos[n], (None, None))[1] for n in order]
        s_ok = [spoken_ok.get(pos[n], (None, None))[1] for n in order]
        both = [(a, b) for a, b in zip(t_ok, s_ok) if a is not None and b is not None]
        better = sum(1 for a, b in both if b and not a)
        worse = sum(1 for a, b in both if a and not b)
        fmt = (lambda k: f"{k}/{len(both)} ({100 * k / len(both):.0f} %)") if both else (lambda k: "–")
        secs = [trans[n]["seconds"] for n in order]
        L.append(f"| {spk} | {len(order)} | {statistics.mean(wers):.2f} | {sum(w == 0 for w in wers)} | "
                 f"{fmt(sum(a for a, _ in both))} | {fmt(sum(b for _, b in both))} | "
                 f"{f'{better} / {worse}' if both else '–'} | {statistics.mean(secs):.1f} s |")
        for n in order:
            cat, req, _, _ = tests[n - 1]
            t = typed_ok.get(pos[n], (None, None))[1]
            s = spoken_ok.get(pos[n], (None, None))[1]
            mark = lambda v: "–" if v is None else ("✓" if v else "✗")
            heard = trans[n]["text"].replace("|", "/")
            detail.append(f"| {spk} | {n} | {cat} | {req} | {heard} | {trans[n]['wer']:.2f} | {mark(t)} | {mark(s)} |")
    if all_wer:
        L += ["", f"All speakers: {len(all_wer)} recordings, mean WER {statistics.mean(all_wer):.2f}, "
                  f"median {statistics.median(all_wer):.2f}."]
    out = HERE / "results" / f"speech_{set_name}.md"
    out.write_text("\n".join(L + detail) + "\n")
    print(f"\nreport: {out}")


def main():
    ap = argparse.ArgumentParser(description="Spoken vs. typed requests (Task 6, RQ1).")
    ap.add_argument("--set", choices=SETS, default="v1")
    ap.add_argument("--speaker", help="only this speaker (folder name)")
    ap.add_argument("--model", default=ev.gm.DEFAULT_MODEL, help="language model")
    ap.add_argument("--whisper", default=speech.DEFAULT_MODEL, help="Whisper model (default: small)")
    ap.add_argument("--device", default=speech.DEFAULT_DEVICE, help="Whisper on cpu (default) or cuda")
    ap.add_argument("--no-run", action="store_true", help="only transcribe and measure the word error rate")
    ap.add_argument("--report", action="store_true", help="only rebuild the report from transcripts and logs")
    args = ap.parse_args()

    tests_file, world_file = SETS[args.set]
    tests = ev.load_tests(HERE / tests_file)
    world = json.loads((HERE / world_file).read_text())
    recs = recordings(args.set, args.speaker)
    if not recs:
        sys.exit(f"no recordings in {ROOT / args.set}/<speaker>/  (record them in the panel, Speech tab)")
    tr = speech.Transcriber(args.whisper, args.device)
    per = {}
    for spk, files in recs.items():
        folder = ROOT / args.set / spk
        print(f"\n== {spk}: {len(files)} recording(s)")
        if args.report:
            trans = {int(k): v for k, v in json.loads((folder / "transcripts.json").read_text()).items()}
        else:
            try:
                trans = transcribe_speaker(tr, tests, world, files, folder)
            except RuntimeError as e:
                sys.exit(str(e))
            write_tests(tests, trans, folder)
            if not args.no_run:
                for kind in ("typed", "spoken"):
                    run(kind, args.set, spk, world_file, folder, args.model)
        per[spk] = {"trans": trans,
                    "typed": outcomes(f"typed-{args.set}-{spk}", folder / "commands_typed.txt", world),
                    "spoken": outcomes(f"spoken-{args.set}-{spk}", folder / "commands_spoken.txt", world)}
    report(args.set, tests, world, per, tr)


if __name__ == "__main__":
    main()
