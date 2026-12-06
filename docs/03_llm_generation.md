# 03 · Mission generation with a local LLM (Task 3)

[`pipeline/generate_mission.py`](../pipeline/generate_mission.py):

```
operator request + world model ──► prompt ──► local LLM (Ollama) ──► Mission JSON ──► checks ──► log
```

## Model and settings

| Setting | Value | Why |
|---|---|---|
| Model | `qwen3:4b` via Ollama | fits a 4 GB laptop GPU |
| Output format | forced to the JSON Schema (`format` = schema) | always parseable JSON |
| Thinking | off | shorter answers and faster responses |
| Temperature / seed | 0 / 42 | repeatable answers |
| Context window | 4096 tokens | prompt about 1,700 tokens (World 1) or 2,300 (World 2); keeps the model mostly on the GPU; correction rounds send only the latest answer and its errors |

## Prompts

| Prompt | World | First used | Change |
|---|---|---|---|
| P1 | 1 | 15 Nov 2026 | first prompt |
| P2 | 1 | 15 Nov 2026 | revised after the first test (default for World 1) |
| P3 | 2 | 5 Dec 2026 | campus: inspections, capabilities, range, no-fly zones, priorities |
| P4 | 2 | 6 Dec 2026 | P3 plus two naming rules after the first World 2 run (default for World 2) |

P2 has five parts:

1. role and task;
2. rules of the mission language;
3. current world state (drones with position, status, battery; places; parcels; limits);
4. allocation rules (only idle drones with enough battery and payload; prefer the suitable drone closest to the parcel);
5. one worked example.

Compare prompts with `--prompt P1` / `--prompt P2` (World 1) or `--prompt P3` / `--prompt P4` (World 2). Logs written before version 1.0 call them v1, v2, v3.3 and v3.4.

```bash
cd pipeline
python3 generate_mission.py "Bring the blood sample to the hospital."
python3 generate_mission.py "..." --show-prompt          # print the prompt only
python3 generate_mission.py "..." --fly                  # also fly it if executable
python3 generate_mission.py --batch commands.txt --prompt P1 --tag v1
python3 generate_mission.py --batch commands.txt --tag v2
```

Main options: `--model`, `--prompt P1|P2|P3|P4`, `--tag`, `--ctx`, `--think on|off`, `--no-format`,
`--correct N` (Task 4), `--feedback all|first`, `--batch FILE`, `--fly`.

## Test set

[`pipeline/commands.txt`](../pipeline/commands.txt) holds eight requests with the expected outcome after `||`,
from one delivery to requests that must be refused (unknown place, parcel too heavy). Example:

```
Bring the blood sample to the hospital, then the medicine to the lab. || p1>hospital then p2>lab
Deliver the heavy box to the hospital. || refuse
```

[`pipeline/score.py`](../pipeline/score.py) compares the latest mission per request with the expectation, without
flying, and reports an allocation ratio (flight distance of the mission ÷ shortest possible distance; 1.00 = optimal).

## Logging

Every call appends one row to `logs/llm_runs.csv` (time, tag, model, prompt version, request, wall time, load time,
answer tokens, tokens per second, correction rounds used, errors per round, outcome, executable, number of tasks,
problems, file); prompt and answer are stored in `logs/llm/`. Logs are not committed (see `.gitignore`).
