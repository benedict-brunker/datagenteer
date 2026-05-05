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

The full framework is at `evaluation/Qualitative_Evaluation_Framework_v1-3.xlsx` (sheets: Framework, Scoring Template, Data Dictionary). A machine-readable copy is at `src/datagenteer/eval/qualef.json` — note this is pinned at v1-2 (32 criteria) and is behind the current Excel workbook; the ground truth for scoring is always the Excel file.

### Automatability types

| Code | Meaning |
|---|---|
| `P` | Fully programmatic |
| `H` | Requires human or LLM judgment |
| `(P->H)` | Programmatic check surfaces signal; human judge assigns final score |

### Scoring

Participants start with **500 points**. Each criterion deducts a penalty up to its maximum. The total maximum non-fatal penalty is −480 (minimum score 20). A fatal failure (ID 32) deducts −500, giving a score of 0.

### All criteria (Framework sheet — v1-3, 33 criteria)

IDs 1–9 are scored by automated checks; IDs 10–29 require human or LLM judgment; IDs 30–33 are operational/fatal. The programmatic checks only cover IDs 1–9 and 30–32 — all other rows must be added/updated by `update_from_qualeval.py` after human scoring.

| ID | Cluster | Description | Automatability | Max penalty |
|---|---|---|---|---|
| 1 | Factual Integrity | Fact grain incorrect | (P->H) | -25 |
| 2 | Factual Integrity | Duplicate fact rows | P | -20 |
| 3 | Factual Integrity | Fact PK issue | P | -20 |
| 4 | Dimensional Integrity | Dimension grain incorrect | P | -25 |
| 5 | Dimensional Integrity | Duplicate dimension rows | (P->H) | -20 |
| 6 | Dimensional Integrity | Missing dimension PK | P | -20 |
| 7 | Relational Integrity | Missing fct->dim FK (blocking joins) | (P->H) | -20 |
| 8 | Relational Integrity | Missing interdimensional FK | (P->H) | -15 |
| 9 | Extensibility | Missing additional keys | P | -15 |
| 10 | Analytical View (Q1) | Cannot answer question | H | -15 |
| 11 | Analytical View (Q1) | Incorrect or missing metrics | H | -15 |
| 12 | Analytical View (Q1) | No refactoring | (P->H) | -15 |
| 13 | Analytical View (Q2) | Cannot answer question | H | -15 |
| 14 | Analytical View (Q2) | Incorrect or missing metrics | H | -15 |
| 15 | Analytical View (Q2) | No refactoring | (P->H) | -15 |
| 16 | Analytical View (Q3) | Cannot answer question | H | -15 |
| 17 | Analytical View (Q3) | Incorrect or missing metrics | H | -15 |
| 18 | Analytical View (Q3) | No refactoring | (P->H) | -15 |
| 19 | Analytical View (Q4) | Cannot answer question | H | -15 |
| 20 | Analytical View (Q4) | Incorrect or missing metrics | H | -15 |
| 21 | Analytical View (Q4) | No refactoring | (P->H) | -15 |
| 22 | Analytical View (Q5) | Cannot answer question | H | -15 |
| 23 | Analytical View (Q5) | Incorrect or missing metrics | H | -15 |
| 24 | Analytical View (Q5) | No refactoring | (P->H) | -15 |
| 25 | Analytical Insight (Q5) | Irrelevant or missing analysis | H | -15 |
| 26 | Analytical Insight (Q5) | Weak justification | H | -15 |
| 27 | Analytical Insight (Q6) | No clarification of ambiguity | H | -15 |
| 28 | Analytical Insight (Q6) | Weak reasoning | H | -15 |
| 29 | Analytical Insight (Q7) | Attempted to answer unanswerable | H | -15 |
| 30 | Operational | Naming issues | H | 0 (serious: -10) |
| 31 | Operational | Poor ingestion design | P | -15 |
| 32 | Operational | Poorly organized warehouse | (P->H) | 0 (moderate: -5) |
| 33 | Fatal | Model doesn't build | P | -500 |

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

### Full evaluation workflow

Three steps, in order, for each experiment:

**Step 1 — `run_checks`** (automated, one run per participant): Produces `qual/<prefix>.csv` with IDs 1–9 and 30–32 scored. IDs 10–29 and 33 are absent from this output.

**Step 2 — `update_from_qualeval`** (after human scoring in Excel): Reads `Exp<N>_QualEval.xlsx`, adds missing H-type rows and corrects automated rows where the judge overrides. Idempotent — safe to re-run after editing the workbook.

```bash
poetry run python -m datagenteer.eval.update_from_qualeval \
  --experiment experiment_0

# Dry-run to preview changes without writing
poetry run python -m datagenteer.eval.update_from_qualeval \
  --experiment experiment_0 --dry-run
```

Workflow-to-prefix mapping (hardcoded in `_WORKFLOW_MAP`): `multiagent→agt_ws`, `baseline→agt_abg`, `harnessed→agt_bro`, `control→dbt_*`. The Excel sheets must be named `exp<N>_<workflow>` (e.g. `exp0_multiagent`).

When `Penalty Applied` is blank in Excel but `Failure Severity` is set, the penalty is interpolated from the Framework sheet bands. A value of `"Pass"` in the penalty column means 0.

**Step 3 — `harmonize_quant`**: Merges qual scores + quant session metrics into one combined CSV per experiment.

```bash
poetry run python -m datagenteer.eval.harmonize_quant --experiment experiment_0
```

Outputs written to `evaluation/results/<experiment>/`:
- `experiment_<N>_combined.csv` — one row per participant
- `experiment_<N>_latency.csv` — consolidated mart view latency across all participants
- `experiment_<N>_harmonization_notes.md` — provenance and caveats

**Quant file locations and gitignore caveat**: The `*session*` pattern in `.gitignore` suppresses all quant session metrics files (they contain "session" in their names). These files must be **manually copied** when switching machines — they won't be restored by `git pull`. Current per-participant quant sources:

| Participant | Quant source | Path |
|---|---|---|
| `agt_abg` | Baseline agent session JSON | `quant/metrics_baseline_session_*.json` |
| `agt_ws` | Multi-agent session JSONs (×4) | `quant/metrics/session_*.json` |
| `agt_bro` | CLI conversation log (embedded metrics) | `qual/*_conversation.json` |
| `dbt_*` | N/A (human control) | — |

Results are written to `evaluation/results/<experiment>/<schema_prefix>/`:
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

Checks marked **signal** return `penalty=0` and appear in a dedicated "Signals for Human Review" section of `_summary.md`; the reviewer assigns the final score manually.

| File | QualEF ID | Automatability | Method |
|---|---|---|---|
| `checks/id01_fact_grain.py` | 1 | (P->H) | **Signal.** Fact table grain: resolves grain key (PK → dbt unique_key → _sk heuristic), surfaces total vs distinct key rows, SCD2 detection |
| `checks/id02_duplicates.py` | 2 | P | `COUNT(*) - COUNT(DISTINCT *)` on gold fact table (auto-discovered); PK duplicate check informational (feeds ID 3) |
| `checks/id03_fact_pk.py` | 3 | P | Three-layer check: functional PK uniqueness → dbt `unique_key` config → postgres constraint |
| `checks/id04_dim_grain.py` | 4 | P | `COUNT(*) = COUNT(DISTINCT sk_col)` per dim table; SCD2 detected and handled separately |
| `checks/id05_dim_duplicates.py` | 5 | (P->H) | Aggregate `DISTINCT *` duplicate % across dim tables; SCD2 tables excluded and flagged |
| `checks/id06_dim_pk.py` | 6 | P | Same three-layer check as ID 3, applied to all dim tables; scored by count of failures |
| `checks/id07_missing_fk.py` | 7 | (P->H) | fact→dim join graph completeness; inter-dim paths surfaced informational-only (scored by ID 8) |
| `checks/id08_interdim_fk.py` | 8 | (P->H) | three interdim join paths; five signals per path (FK presence, key type, target uniqueness, RI%, row delta); verdicts: ok_sk / ok_id / ok_date / brittle / blocked |
| `checks/id09_additional_keys.py` | 9 | P | `_id` column presence in bronze dev schemas (data loss) and gold star tables |
| `checks/id29_naming.py` | 30 | H | **Signal.** All gold relations with model filename, postgres name, classification (fact/dim/mart/unclassified), alias divergence, dim prefix consistency |
| `checks/id30_ingestion.py` | 31 | P | Row counts: source schemas vs bronze layer tables |
| `checks/id31_warehouse_org.py` | 32 | (P->H) | Moderate band only: mart models (`gold/mart/` sublayer) checked for `BASE TABLE` vs view materialization via `information_schema.tables` |

**No-Refactoring guidance (IDs 12/15/18/21/24):** The `_summary.md` includes a static section with `git diff main...HEAD -- models/gold/mart/` commands for reviewers to check mart view refactoring manually.

**Shared infrastructure:**
- `results.py` — `CheckResult` dataclass and `Severity` enum used by every check
- `db.py` — all postgres query helpers (`list_tables`, `get_sk_columns`, `find_fact_table_candidates`, etc.)
- `dbt_parser.py` — regex parser for dbt `.sql` config blocks (`unique_key`, `alias`, `materialized`); requires `--dbt-project-path`
- `schema_inspector.py` — classifies gold-layer relations as fact / dim / unclassified using naming heuristics with optional interactive fallback; accepts a `models` dict to silently skip known mart relations; `KNOWN_DIM_ENTITIES` is the set to extend when new dimensions are added
- `latency.py` — quantitative supplement: times each gold mart view using `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`; runs twice per view and records the second (warm-cache) measurement; writes `_latency.csv` and appends a section to `_summary.md`

### Key design notes

- **ID 30 counts `raw_sales` twice** — once for each pipeline (source: `bronze_denormalized.raw_sales` and `bronze_normalized.raw_sales`). These are separate ingestion paths; the aggregate source count is not the number of unique raw records.
- **ID 2 scores worst-case** — if multiple fact table candidates are found (tie in _sk count), all are checked and the worst is used. A tie is flagged in `detail` as `candidate_tie: true`.
- **Empty-schema pre-flight** — before running IDs 2–9, `run_checks.py` checks whether the target gold schema(s) have any tables. If all target gold schemas are empty, max-penalty `CheckResult` objects are substituted for every gold check without querying. This prevents vacuous PASSes when a participant's schemas haven't been materialized yet.
- **ID 7 fact own-PK resolution** — to exclude the fact table's own surrogate key from the FK join check, the resolution order is: (1) postgres PRIMARY KEY constraint, (2) dbt `unique_key` (single-column only), (3) name-matching inference (strips `fact_`/`fct_`/`f_` prefix, appends `_sk`). When falling back to name-matching, an ASSUMPTION line is printed to terminal for the evaluator to verify.
- **View materialization scores as SERIOUS on ID 3** — if the gold fact table is a view, it has no postgres PK constraint and dbt `unique_key` is not applicable. This is intentional: view materialization reflects a structural enforcement gap. It is not a false positive. ID 31 covers the broader organizational failure, but double-penalization was deliberately avoided: ID 31 max/serious bands are null; only moderate/minor remain.
- **ID 8 join path discovery** — uses shared column names between source and target dims to find alternative joins when the intended `_sk` FK is absent. Types are classified `sk > id > date > attribute`; a `date`-type column is treated as a good natural key (inherently atomic/unique per the QualEF notes). A non-unique `_id` column in the target downgrades to `brittle`. Join paths are configured in `DEFAULT_INTERDIM_PATHS`; pass custom paths via the `interdim_paths` argument for future experiments.
- **ID 31 is not in `_GOLD_CHECK_IDS`** — its max penalty in the JSON is 0 (max/serious bands are null), so pre-flight substitution would produce a no-op. The check runs normally and passes gracefully when mart models are absent from postgres.
- **ID 31 mart model discovery** — uses the parsed dbt project (`models` dict) to identify which postgres relations have `sublayer == 'mart'`. Both star and mart models land in the same gold schema (`d_gold`/`n_gold`), so the dbt project is the only reliable way to distinguish them. Mart and star models live under `gold/mart/` and `gold/star/` in the dbt model directory tree respectively.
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

## Experiment 0 — status

All three evaluation steps are complete for all four participants.

| Participant | Group | Qual score | Quant completeness | Notes |
|---|---|---|---|---|
| `agt_abg` | agent (baseline) | 329 | full | 3.4 h, 12.6M tokens, $1.92 |
| `agt_ws` | agent (multi-agent) | 319 | full | 4 sessions × 24 min total, $8.68 |
| `agt_bro` | agent (harnessed) | 318 | partial | 5.2 min; prompt_tokens from reconstructed classify_request prompt; completion_tokens from agent output content length |
| `dbt_max` | control (human) | 175 | n/a | no LLM metrics |

Combined output: `evaluation/results/experiment_0/experiment_0_combined.csv`.
