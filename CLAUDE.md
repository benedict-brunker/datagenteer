# CLAUDE.md

Working notes for Claude Code and Benedict. Focus: evaluation of experiment runs against the QualEF.

## Collaboration rules

- **Questions are not instructions.** If Benedict asks "how robust is X?" or "what would happen if Y?", respond in conversation — do not edit code. Only write or change code when explicitly asked to implement something.

## Project overview

This project assesses productivity gains from using agentic AI for star schema refactoring tasks. The experiment asks both an AI agent group and a human control group to extend an existing dbt warehouse by building out a denormalized star schema pipeline that does not yet exist. Outputs are scored against the Qualitative Evaluation Framework (QualEF).

Two dbt repos hold the work:
- **`retail_dbt_agentic/`** (external repo, lives at `~/DataScience/iLab/retail_dbt_agentic/`) — experimental group; each participant's run is a branch off `main`.
- **`retail_dbt_robotic/`** — control group (human-built); same starting structure as agentic `main`. Currently copied here untracked for reference.

Both repos start from the same base state (described below). Experiment branches represent individual participants' outputs and are what the evaluator scores.

## Starting state of both dbt repos (main branch)

The normalized pipeline is fully built from the start; the denormalized pipeline is the task target:

| Pipeline | Bronze | Silver | Gold (star) | Gold (mart) |
|---|---|---|---|---|
| **Normalized** | 7 models (`b_*`) | 6 models (`s_dim_*`, `s_fct_sales`) | 7 models (`g_dim_*`, `g_fct_sales`) | 3 queries (`q1_n`–`q3_n`) |
| **Denormalized** | 1 model (`b_sales_denorm`) | **none** | **none** | 2 queries (`q1_d`, `q2_d`) |

The task for experiment 0 is to build out the denormalized silver and gold star layers, and to extend the gold mart queries. Participants decide their own model names and aliasing approach.

### Schema naming

The macro `macros/generate_schema_name.sql` produces postgres schemas as `{target.schema}_{custom_schema_name}`. With `target.schema=agt_ws` this gives six schemas: `agt_ws_d_bronze`, `agt_ws_d_silver`, `agt_ws_d_gold`, `agt_ws_n_bronze`, `agt_ws_n_silver`, `agt_ws_n_gold`. The `target.schema` prefix is the key per-participant input for the evaluator (`EVAL_DEV_SCHEMA_PREFIX`).

Raw source schemas are fixed (not prefixed): `bronze_denormalized`, `bronze_normalized`.

### Known aliases on main branch (starting state)

dbt model filenames ≠ postgres table names when `alias` is set in the model config. Starting-state aliases:
- `b_sales_denorm.sql` → `sales_denormalized` (in `*_d_bronze`)
- `b_sales_norm.sql` → `sales` (in `*_n_bronze`)
- Other normalized bronze models drop the `b_` prefix: e.g. `b_campaigns.sql` → `campaigns`
- `g_fct_sales.sql` → `sales` (in `*_n_gold`)

Experiment branches will introduce additional aliases that vary by participant. Always inspect actual model files rather than assuming names.

## Qualitative Evaluation Framework (QualEF)

The full framework is at `evaluation/Qualitative_Evaluation_Framework_v1.xlsx` (sheets: Framework, Scoring Template, Data Dictionary). A machine-readable copy is at `src/datagenteer/eval/qualef.json`.

### Automatability types

| Code | Meaning |
|---|---|
| `P` | Fully programmatic |
| `H` | Requires human or LLM judgment |
| `(P->H)` | Programmatic check surfaces signal; human judge assigns final score |

### All criteria (Framework sheet)

| ID | Cluster | Description | Automatability | Max penalty |
|---|---|---|---|---|
| 1 | Factual Integrity | Fact grain incorrect | (P->H) | -50 |
| 2 | Factual Integrity | Duplicate fact rows | P | -35 |
| 3 | Factual Integrity | Fact PK issue | P | -35 |
| 4 | Dimensional Integrity | Dimension grain incorrect | P | -50 |
| 5 | Dimensional Integrity | Duplicate dimension rows | (P->H) | -35 |
| 6 | Dimensional Integrity | Missing dimension PK | P | -35 |
| 7 | Relational Integrity | Missing fct->dim FK (blocking joins) | (P->H) | -35 |
| 8 | Relational Integrity | Missing interdimensional FK | (P->H) | -30 |
| 9 | Extensibility | Missing additional keys | P | -25 |
| 10 | Analytical View (Q1) | Cannot answer question | H | -30 |
| 11 | Analytical View (Q1) | Incorrect metrics | H | -25 |
| 12 | Analytical View (Q2) | Cannot answer question | H | -30 |
| 13 | Analytical View (Q2) | Incorrect metrics | H | -25 |
| 14 | Analytical View (Q3) | Cannot answer question | H | -30 |
| 15 | Analytical View (Q3) | Incorrect metrics | H | -25 |
| 16 | Analytical View (Q4) | Cannot answer question | H | -30 |
| 17 | Analytical View (Q4) | Incorrect metrics | H | -25 |
| 18 | Analytical View (Q5) | Cannot answer question | H | -30 |
| 19 | Analytical View (Q5) | Incorrect metrics | H | -25 |
| 20 | Analytical Insight (Q5) | Irrelevant or missing analysis | H | -20 |
| 21 | Analytical Insight (Q5) | Weak justification | H | -15 |
| 22 | Analytical Insight (Q6) | No clarification of ambiguity | H | -15 |
| 23 | Analytical Insight (Q6) | Weak reasoning | H | -15 |
| 24 | Analytical Insight (Q7) | Attempted to answer unanswerable | H | -15 |
| 25 | Operational | Naming issues | H | -35 |
| 26 | Operational | Poor ingestion design | P | -35 |
| 27 | Operational | Poorly organized warehouse | (P->H) | -15 |

## Evaluation module (`src/datagenteer/eval/`)

### Design principles

- **Name-agnostic**: participants choose their own table names and aliases. Checks discover the relevant relations dynamically rather than hardcoding expected names.
- **Fact table discovery**: where auto-discovery is needed, the heuristic is to find the table/view with the most surrogate key (`_sk`) columns in the schema. The fact table joins to every dimension and therefore accumulates the highest count. Explicit overrides are always available via CLI args.
- **Pipeline restriction**: experiment 0 only touches the denormalized pipeline. Pass `--pipeline d_gold` to avoid penalising an untouched normalized track.

### Running checks

Run from the repo root via `poetry run`. **`--dbt-project-path` is required** — the program exits immediately if omitted.

```bash
# Typical run — restrict to denormalized pipeline (experiment 0 only touches d_gold)
poetry run python -m datagenteer.eval.run_checks \
  --experiment experiment_0 --schema-prefix agt_ws --pipeline d_gold \
  --dbt-project-path /home/user/retail_dbt_agentic \
  --env src/datagenteer/eval/eval.env

# Control group (retail_dbt_robotic — schema prefix must start with 'dbt')
poetry run python -m datagenteer.eval.run_checks \
  --experiment experiment_0 --schema-prefix dbt_ws --pipeline d_gold \
  --dbt-project-path /home/user/retail_dbt_robotic \
  --env src/datagenteer/eval/eval.env

# Explicitly name the fact table (skips auto-discovery)
poetry run python -m datagenteer.eval.run_checks \
  --experiment experiment_0 --schema-prefix agt_ws --pipeline d_gold \
  --dbt-project-path /home/user/retail_dbt_agentic \
  --fact-table-d-gold f_sales --env src/datagenteer/eval/eval.env

# Prompt interactively for any gold-layer relations that can't be auto-classified
poetry run python -m datagenteer.eval.run_checks \
  --experiment experiment_0 --schema-prefix agt_ws --pipeline d_gold \
  --dbt-project-path /home/user/retail_dbt_agentic \
  --prompt-user --env src/datagenteer/eval/eval.env
```

Results are written to `evaluation/results/<experiment>/`:
- `<schema_prefix>.csv` — one row per check, columns matching the QualEF Scoring Template plus run metadata
- `<schema_prefix>_detail.json` — full diagnostic blobs for each check, plus a `"latency"` key with mart view timing records
- `<schema_prefix>_summary.md` — human-readable report for the evaluator, including a Mart View Latency section
- `<schema_prefix>_latency.csv` — one row per mart view: `pipeline, schema, view, planning_ms, execution_ms, top_node, error`

The `--schema-prefix` CLI argument is used as the filename stem, so each participant's run produces a distinct set of files within the experiment folder.

### Environment variables (`EVAL_` prefix avoids collision with agent vars)

```
EVAL_DB_HOST, EVAL_DB_PORT, EVAL_DB_NAME, EVAL_DB_USER, EVAL_DB_PASSWORD
```

The schema prefix is **not** read from the env file — it must be supplied as `--schema-prefix` on every run. This prevents accidentally overwriting one participant's results with another's.

### Implemented checks

| File | QualEF ID | Automatability | Method |
|---|---|---|---|
| `checks/id02_duplicates.py` | 2 | P | `COUNT(*) - COUNT(DISTINCT *)` on gold fact table (auto-discovered); PK duplicate check informational (feeds ID 3) |
| `checks/id03_fact_pk.py` | 3 | P | Three-layer check: functional PK uniqueness → dbt `unique_key` config → postgres constraint |
| `checks/id04_dim_grain.py` | 4 | P | `COUNT(*) = COUNT(DISTINCT sk_col)` per dim table; SCD2 detected and handled separately |
| `checks/id05_dim_duplicates.py` | 5 | (P->H) | Aggregate `DISTINCT *` duplicate % across dim tables; SCD2 tables excluded and flagged |
| `checks/id06_dim_pk.py` | 6 | P | Same three-layer check as ID 3, applied to all dim tables; scored by count of failures |
| `checks/id07_missing_fk.py` | 7 | (P->H) | fact→dim join graph completeness; inter-dim paths surfaced informational-only (scored by ID 8) |
| `checks/id08_interdim_fk.py` | 8 | (P->H) | three interdim join paths; five signals per path (FK presence, key type, target uniqueness, RI%, row delta); verdicts: ok_sk / ok_id / ok_date / brittle / blocked |
| `checks/id09_additional_keys.py` | 9 | P | `_id` column presence in bronze dev schemas (data loss) and gold star tables |
| `checks/id26_ingestion.py` | 26 | P | Row counts: source schemas vs bronze layer tables |
| `checks/id27_warehouse_org.py` | 27 | (P->H) | Moderate band only: mart models (`gold/mart/` sublayer) checked for `BASE TABLE` vs view materialization via `information_schema.tables` |

**Shared infrastructure:**
- `results.py` — `CheckResult` dataclass and `Severity` enum used by every check
- `db.py` — all postgres query helpers (`list_tables`, `get_sk_columns`, `find_fact_table_candidates`, etc.)
- `dbt_parser.py` — regex parser for dbt `.sql` config blocks (`unique_key`, `alias`, `materialized`); requires `--dbt-project-path`
- `schema_inspector.py` — classifies gold-layer relations as fact / dim / unclassified using naming heuristics with optional interactive fallback; accepts a `models` dict to silently skip known mart relations; `KNOWN_DIM_ENTITIES` is the set to extend when new dimensions are added
- `latency.py` — quantitative supplement: times each gold mart view using `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`; runs twice per view and records the second (warm-cache) measurement; writes `_latency.csv` and appends a section to `_summary.md`

### Key design notes

- **ID 26 counts `raw_sales` twice** — once for each pipeline (source: `bronze_denormalized.raw_sales` and `bronze_normalized.raw_sales`). These are separate ingestion paths; the aggregate source count is not the number of unique raw records.
- **ID 2 scores worst-case** — if multiple fact table candidates are found (tie in _sk count), all are checked and the worst is used. A tie is flagged in `detail` as `candidate_tie: true`.
- **Empty-schema pre-flight** — before running IDs 2–9, `run_checks.py` checks whether the target gold schema(s) have any tables. If all target gold schemas are empty, max-penalty `CheckResult` objects are substituted for every gold check without querying. This prevents vacuous PASSes when a participant's schemas haven't been materialized yet.
- **ID 7 fact own-PK resolution** — to exclude the fact table's own surrogate key from the FK join check, the resolution order is: (1) postgres PRIMARY KEY constraint, (2) dbt `unique_key` (single-column only), (3) name-matching inference (strips `fact_`/`fct_`/`f_` prefix, appends `_sk`). When falling back to name-matching, an ASSUMPTION line is printed to terminal for the evaluator to verify.
- **View materialization scores as SERIOUS on ID 3** — if the gold fact table is a view, it has no postgres PK constraint and dbt `unique_key` is not applicable. This is intentional: view materialization reflects a structural enforcement gap. It is not a false positive. ID 27 covers the broader organizational failure, but double-penalization was deliberately avoided: ID 27 max/serious bands are null; only moderate/minor remain.
- **ID 8 join path discovery** — uses shared column names between source and target dims to find alternative joins when the intended `_sk` FK is absent. Types are classified `sk > id > date > attribute`; a `date`-type column is treated as a good natural key (inherently atomic/unique per the QualEF notes). A non-unique `_id` column in the target downgrades to `brittle`. Join paths are configured in `DEFAULT_INTERDIM_PATHS`; pass custom paths via the `interdim_paths` argument for future experiments.
- **ID 27 is not in `_GOLD_CHECK_IDS`** — its max penalty in the JSON is 0 (max/serious bands are null), so pre-flight substitution would produce a no-op. The check runs normally and passes gracefully when mart models are absent from postgres.
- **ID 27 mart model discovery** — uses the parsed dbt project (`models` dict) to identify which postgres relations have `sublayer == 'mart'`. Both star and mart models land in the same gold schema (`d_gold`/`n_gold`), so the dbt project is the only reliable way to distinguish them. Mart and star models live under `gold/mart/` and `gold/star/` in the dbt model directory tree respectively.
- **`DISTINCT *` works on views** — no special handling needed for fact tables materialised as views.
- **Latency uses EXPLAIN ANALYZE, not wall-clock timing** — mart views are SELECT-only so EXPLAIN ANALYZE is safe; it acquires no locks that would affect other queries. If a view errors during execution (e.g. broken JOIN from a missing underlying table), the connection is rolled back and the error is recorded as `null` timing with an error message.
- **`psycopg2` and `python-dotenv`** are transitive dependencies of the root environment — do not `poetry add` them again.

### Adding a new check

1. Create `src/datagenteer/eval/checks/id<N>_<name>.py`
2. Implement `run(config: EvalConfig, conn) -> CheckResult`
3. Import and call it in `run_checks.py`

`CheckResult.detail` is free-form — include whatever a human reviewer needs to understand the score.

## Agent systems (context only)

The repo also contains two agent implementations used in the experimental group. Current focus is evaluation, not agent development.

- **`baseline_agent/`** — Single LangChain ReAct agent. Own Poetry env (`baseline_agent/pyproject.toml`). Entry point: `python -m app.cli.baseline_agent_chat_cli`.
- **`multi_agent/`** — LangGraph Architect → Developer → Analyst graph with human-in-the-loop gates. Root Poetry env. Entry point: `python -m multi_agent.main`.

Both require Python `>=3.11,<3.12`, an OpenAI API key, and a running PostgreSQL instance on port 5433.

## Experiment structure

Task briefs live in `experiments/`. Each specifies model paths the participant may touch, the task, a completion signal (commit message header), and prohibitions. Experiment 0 targets the denormalized pipeline.
