# Pipeline · Tasks 2–4 and evaluation

| File | Purpose | Docs |
|---|---|---|
| `mission_schema.json` | Mission language (JSON Schema, draft 2020-12) | [02](../docs/02_mission_language.md) |
| `world.json` | Drones, places, parcels, limits (test values) | [02](../docs/02_mission_language.md) |
| `examples/` | valid missions, form errors, meaning errors | [02](../docs/02_mission_language.md) |
| `check_missions.py` | checks all examples against the schema | [02](../docs/02_mission_language.md) |
| `fly_mission.py` | executes a mission in the simulator (altitude layers) | [02](../docs/02_mission_language.md) |
| `generate_mission.py` | request → local LLM → mission; correction loop; logging | [03](../docs/03_llm_generation.md), [04](../docs/04_validators.md) |
| `validators.py` | schema and semantic rules with plain-language errors | [04](../docs/04_validators.md) |
| `score.py` | scores generated missions against expected outcomes | [03](../docs/03_llm_generation.md) |
| `commands.txt`, `commands_3to6.txt` | test requests with expected outcomes | [03](../docs/03_llm_generation.md) |
| `run_pipeline.py` | whole chain: request → LLM → validators → 4D compiler → flight, with stage times | [Task 5](../task5_compiler/README.md) |
| `commands_eval.txt` | evaluation test set: 25 requests in 6 categories with expected outcomes | [05](../docs/05_results.md) |
| `run_eval.py` | runs the evaluation set once and compares LLM only vs. validators with 0/1/3 correction rounds | [05](../docs/05_results.md) |
| `world_v3.json`, `mission_schema_v3.json` | world v3 (campus of the Webots scene: inspections, buildings) and mission language v0.2 with `inspect` | [06](../docs/06_world_v3.md) |
| `allocator.py` | RQ3: code chooses the drones for the model's jobs (`--allocator`) | [06](../docs/06_world_v3.md#allocator-rq3) |
| `geometry.py` | distances, inspection flights and battery estimate for world v3 | [06](../docs/06_world_v3.md) |
| `examples_v3/` | valid and broken missions for world v3 | [06](../docs/06_world_v3.md) |
| `commands_eval_v3.txt`, `commands_eval_v3_new.txt` | evaluation sets for world v3: 51 + 17 requests in 7 categories, with fleet states | [06](../docs/06_world_v3.md#test-sets) |

Run all commands from this folder. Logs, missions and flight outputs (`logs/`, `missions/`, `flight_*.csv`,
`events_*.csv`, `*.png`) are not committed. Evaluation reports are written to `results/`.
