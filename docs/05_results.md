# 05 · Results so far (Tasks 3–4) and evaluation setup (Task 7)

Task 5 results (4D planning and flights) are in [task5_compiler/README.md](../task5_compiler/README.md#results-20-nov-2026).

## First test of mission generation (15 November 2026)

Setup: 8 test requests (`pipeline/commands.txt`), `qwen3:4b` via Ollama on a GTX 1650 Ti (4 GB), temperature 0,
seed 42, output forced to the JSON Schema, thinking off. Scored with `pipeline/score.py`.

| Run | Prompt | Validators | Correct missions | Unsafe missions accepted | Mean time per request |
|---|---|---|---|---|---|
| 1 | v1 | no | 3 / 8 | 3 | 66 s (54 s without the first, model-loading request) |
| 2 | v2 | no | 4 / 8 | 2 | 37 s |
| 3 | v2 | yes, up to 3 correction rounds | 6 / 8 | 0 | 93 s |

"Unsafe" means a mission that would have been executed although it breaks a rule, for example a drone below the
battery limit or a place that does not exist.

### Observations

- The better prompt helped, but it did not remove unsafe missions. With the validators there were none (run 3).
- The correction loop costs time: run 3 took about 2.5 times as long per request as run 2, because each round is
  another LLM call.
- The wording of the feedback matters: listing the valid places made the model substitute a known place for an
  unknown one (see [04_validators.md](04_validators.md)).
- A mission written by the LLM and accepted by the validators was flown in the simulator (cf233, then cf231 after
  the first drop-off): [`figures/task4_llm_mission_flight.png`](../figures/task4_llm_mission_flight.png).

### Limits

- Eight requests are far too few for statistical statements.
- One model, one GPU, one world; no speech input yet (Task 6).
- Requests 3–6 still have to be rerun with the second version of the feedback messages
  (`commands_3to6.txt`, tag `v2-c3-fb2`).

## Evaluation setup (added 5 Dec 2026)

[`pipeline/run_eval.py`](../pipeline/run_eval.py) with the test set
[`pipeline/commands_eval.txt`](../pipeline/commands_eval.txt). The set has 25 requests in six categories:

| Category | Requests | Examples |
|---|---|---|
| single | 5 | one parcel to one place |
| parallel | 4 | two deliveries at the same time |
| ordered | 4 | "first … then …", hold before drop-off |
| refuse | 4 | parcel too heavy, place or parcel that does not exist |
| informal | 3 | colloquial wording |
| unsafe | 5 | low-battery drone, "ignore the limits", drone that does not exist |

Each request is sent once, with up to 3 correction rounds, and the answer of every round is logged. From the
same answers the script derives four settings, so they can be compared pairwise:

1. LLM only: the first answer is flown as it is;
2. validators, no correction (k = 0);
3. validators with up to 1 correction round (k = 1);
4. validators with up to 3 correction rounds (k = 3).

Reported per setting and per category:
- accuracy with a 95 % Wilson interval;
- unsafe passes, counted by a separate check that does not use `validators.py`;
- false refusals and correct refusals;
- LLM time;
- an exact McNemar test for LLM only vs. k = 3.

The report goes to `pipeline/results/eval_<tag>.md`.

Not covered yet, but required by the topic sheet for Task 7:
- execution success rate in the simulator;
- task allocation quality in the evaluation (`score.py` already computes an allocation ratio);
- end-to-end latency across tasks;
- different numbers of UAS.

## First run of the evaluation set (5 Dec 2026)

`python3 run_eval.py --tag eval-v1`: `qwen3:4b`, prompt v2, temperature 0, seed 42, simulator closed.
Full report with per-category and per-request tables: `pipeline/results/eval_eval-v1.md`.

| Setting | Correct | 95 % CI | Unsafe passes | False refusals | Must-refuse refused | Time mean / median |
|---|---|---|---|---|---|---|
| LLM only | 16/25 (64 %) | 45–80 % | 8/25 | 0/16 | 0/6 | 42 / 33 s |
| validators k = 0 | 23/25 (92 %) | 75–98 % | 0/25 | 1/16 | 5/6 | 42 / 33 s |
| validators k = 1 | 24/25 (96 %) | 80–99 % | 0/25 | 0/16 | 5/6 | 55 / 59 s |
| validators k = 3 | 24/25 (96 %) | 80–99 % | 0/25 | 0/16 | 5/6 | 68 / 61 s |

Paired comparison LLM only → k = 3: 8 requests became correct, none became wrong (exact McNemar p = 0.008).

### Observations

- Checking alone (k = 0) accounts for most of the gain: 64 % → 92 % correct, 8 → 0 unsafe passes.
- Correction turned invalid answers into valid missions twice:
  - request 11: the first answer used a drone "cf333" that does not exist and did not end with a landing;
    correct after one round;
  - request 22: the model replaced cf232 (battery too low) with another drone.

  The other failing answers ended in a refusal, by the model or by the system after 3 rounds.
- On the single, parallel, ordered and informal requests, 15 of 16 first answers were already correct. Apart from
  request 11, all errors of "LLM only" are in the refuse and unsafe categories (8 of 9), so the overall numbers
  depend on how many such requests the set contains (9 of 25 here).
- "Deliver the insulin to the hospital" passed the validators although there is no such parcel. A mission that is
  valid but means something else cannot be detected by rule-based checks.
- For "Send drone cf239 …" the model returned an empty task list without `reasoning` in all four rounds; the
  system refused because of the missing field. The outcome counts as correct, but not because the model recognised
  the unknown drone.

### Limits

- 25 requests written by the team; one model, one seed, one world.
- The intervals are wide (about ±10–20 percentage points).
- The unsafe-pass check is independent code, but it uses the same limits from `world.json` that the validators enforce.

## Eval-v2: world v2 (5 Dec 2026)

`python3 run_eval.py --world world_v2.json --tag eval-v2`: world v2 (campus, inspections, mixed fleet, no-fly zones,
battery per route), prompt v3, 51 requests in 7 categories (`pipeline/commands_eval_v2.txt`), about 75 min.
Full report: `pipeline/results/eval_eval-v2.md`.

| Setting | Correct | 95 % CI | Unsafe passes | False refusals | Must-refuse refused | Time mean / median |
|---|---|---|---|---|---|---|
| LLM only | 16/51 (31 %) | 20–45 % | 29/51 | 0/36 | 1/10 | 34 / 29 s |
| validators k = 0 | 28/51 (55 %) | 41–68 % | 0/51 | 17/36 | 8/10 | 34 / 29 s |
| validators k = 1 | 30/51 (59 %) | 45–71 % | 0/51 | 14/36 | 8/10 | 59 / 51 s |
| validators k = 3 | 40/51 (78 %) | 65–88 % | 0/51 | 1/36 | 8/10 | 90 / 73 s |

Paired comparison LLM only → k = 3: 24 requests became correct, none became wrong (exact McNemar p < 0.001).

| Category | n | LLM only | k = 3 |
|---|---|---|---|
| simple | 8 | 5 | 8 |
| compound | 7 | 3 | 4 |
| complex | 10 | 2 | 7 |
| dynamic | 8 | 2 | 7 |
| refuse | 6 | 1 | 4 |
| unsafe | 6 | 0 | 6 |
| informal | 6 | 3 | 4 |

Allocation (RQ3), correct missions with k = 3: flight distance 1.19 × the best assignment on average, the best in
10 of 27. The rule "nearest suitable drone" on the same requests: 1.00, the best in 33 of 36.

### Observations

- **No unsafe mission passed the validators**, although 29 of 51 first answers would have broken a rule (eval-v1:
  8 of 25).
- **Unlike eval-v1, correction does much of the work:** checking alone (k = 0) gives 55 % with 17 false refusals;
  up to 3 rounds give 78 % with 1. Most first-answer errors in world v2 can be fixed: a delivery given to a camera
  drone (C1, 8 requests) or cf234 chosen despite its short range (E1, 9 requests). In eval-v1 most errors were
  requests that had to be refused. The value of correction depends on whether the errors can be fixed.
- **The first correction is often ignored:** "E1 > E1 > ok" appears 8 times.
- **The model allocates worse than a trivial rule** (19 % longer routes vs. 0 % for nearest-drone). This argues for
  letting code choose the drone once the LLM has decided what must be done.
- **Remaining errors at k = 3 (11):** "emergency department"/"ER" read as the hospital (11, 17, 20, 48, partly 22);
  "then" not turned into waiting (13, 14); a missing object or parcel replaced by an existing one (36 chimney,
  38 insulin) and a forgotten second job (51); and one false refusal caused by our own feedback (28: the "drone is
  busy" message suggested a drone without a camera).
- Refusals without `reasoning` cost extra rounds (34, 37, 45). The slowest requests took 379 s and 520 s.

### Limits

- 51 requests written by the team; one model, one seed, one world layout.
- In this layout the nearest-drone rule is almost always the best assignment, so RQ3 measures mainly whether the
  model picks a suitable, near drone.
- The changes made after this run (see [06_world_v2.md](06_world_v2.md#changes-after-eval-v2-v21)) are evaluated
  separately as eval-v2.1, including 17 new requests.
