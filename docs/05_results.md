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

## Evaluation setup (added 5 Dec 2026, not run yet)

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
