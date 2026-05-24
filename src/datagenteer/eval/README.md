# Evaluation Module — `datagenteer.eval` (v0.1.1)

Scores participant outputs from the iLab experiment against the **Qualitative Evaluation Framework (QualEF)**. The module connects to the participant's PostgreSQL schemas, inspects the structure and quality of their dbt-built warehouse, and produces a combined score with full supporting evidence.

---

## Module layout

```
eval/
├── run_checks.py           Step 1 — automated QualEF checks per participant
├── update_from_qualeval.py Step 2 — sync human scores from Excel workbook
├── harmonize_quant.py      Step 3 — merge qual + quant metrics into combined CSVs
├── analyze.py              Step 4 — score, rank, and output results
├── _scoring.py             Pure scoring functions (used by analyze.py)
│
├── checks/                 One file per implemented QualEF criterion
├── core/                   Shared infrastructure (config, db, results, idem)
├── warehouse/              dbt parsing and DB introspection (dbt_parser, latency, schema_inspector)
└── reporting/              Output generation (markdown_report, viz)
```

---

## Prerequisites

- Python 3.11, Poetry environment installed (`poetry install` from the repo root)
- The participant's dbt project checked out to their experiment branch
- Access to the experiment PostgreSQL database
- `eval.env` at the repo root (see `.env.example`)

---

## Full evaluation workflow

Three steps run once per participant; the fourth aggregates all participants.

### Step 1 — `run_checks` (automated, per participant)

Runs all implemented QualEF checks and writes per-participant output files.

```bash
# Experiment 1 (unified gold pipeline — default, no --pipeline needed)
poetry run python -m datagenteer.eval.run_checks \
  --experiment experiment_1 \
  --schema-prefix agt_ws \
  --dbt-project-path /path/to/retail_dbt_agentic \
  --env eval.env

# Experiment 0 (denormalized pipeline only)
poetry run python -m datagenteer.eval.run_checks \
  --experiment experiment_0 \
  --schema-prefix agt_ws \
  --pipeline d_gold \
  --dbt-project-path /path/to/retail_dbt_agentic \
  --env eval.env
```

Outputs written to `evaluation/results/<experiment>/<schema_prefix>/`:

| File | Contents |
|------|----------|
| `<prefix>.csv` | One row per check — suitable for cross-participant aggregation |
| `<prefix>_detail.json` | Full diagnostic blobs for each check, plus mart view latency records |
| `<prefix>_summary.md` | Human-readable report for the evaluator |
| `<prefix>_latency.csv` | One row per mart view: `execution_ms`, sentinel values for absent/timeout |

**`run_checks` CLI options:**

| Argument | Required | Description |
|----------|----------|-------------|
| `--experiment` | Yes | Experiment folder name (e.g. `experiment_0`) |
| `--schema-prefix` | Yes | Participant's `target.schema` prefix (e.g. `agt_ws`) |
| `--dbt-project-path` | Yes | Path to the participant's dbt project on their experiment branch |
| `--env` | No | Path to env file (default: `eval.env` at repo root) |
| `--pipeline` | No | Restrict to one pipeline: `d_gold`, `n_gold`, or `gold`. Default: experiment-appropriate (`gold` for Exp 1, `d_gold`+`n_gold` for Exp 0) |
| `--fact-table-d-gold` | No | Override auto-discovery of the denormalized fact table |
| `--fact-table-n-gold` | No | Override auto-discovery of the normalized fact table |
| `--prompt-user` | No | Interactively classify unrecognized gold-layer relations |

**Schema prefix guard:** the program enforces that `retail_dbt_agentic` → prefix starts with `agt`, `retail_dbt_robotic` → prefix starts with `dbt`. A mismatch aborts immediately.

---

### Step 2 — `update_from_qualeval` (after human scoring in Excel)

Reads `evaluation/results/<experiment>/Exp<N>_QualEval.xlsx`, adds H-type criterion rows, and corrects any automated rows the judge has overridden. Idempotent — safe to re-run after editing the workbook.

```bash
poetry run python -m datagenteer.eval.update_from_qualeval \
  --experiment experiment_0

# Preview changes without writing
poetry run python -m datagenteer.eval.update_from_qualeval \
  --experiment experiment_0 --dry-run
```

---

### Step 3 — `harmonize_quant` (merge qual + quant)

Merges all per-participant qual CSVs with quantitative session metrics (token costs, labour time) into one combined CSV per experiment.

```bash
poetry run python -m datagenteer.eval.harmonize_quant \
  --experiment experiment_0
```

Outputs:
- `evaluation/results/<experiment>/experiment_<N>_combined.csv` — one row per participant
- `evaluation/results/<experiment>/experiment_<N>_latency.csv` — consolidated mart view latency
- `evaluation/results/<experiment>/experiment_<N>_harmonization_notes.md`

---

### Step 4 — `analyze` (score and rank)

Runs the full scoring pipeline: syncs Excel (unless `--skip-sync`), re-generates combined CSVs, applies per-experiment config overrides, computes normalized scores, and writes rankings.

```bash
poetry run python -m datagenteer.eval.analyze \
  --experiment experiment_1 \
  --env eval.env

# Skip re-sync (use existing CSVs — for finalized experiments)
poetry run python -m datagenteer.eval.analyze \
  --experiment experiment_1 --skip-sync

# Dry-run: print what would be written without writing
poetry run python -m datagenteer.eval.analyze \
  --experiment experiment_1 --skip-sync --dry-run
```

**`analyze` CLI options:**

| Argument | Required | Description |
|----------|----------|-------------|
| `--experiment` | Yes | Experiment folder name |
| `--env` | No | Path to env file (passed through to `harmonize_quant` for DB access) |
| `--dbt-project-path` | No | Fallback dbt project path if `mart_views.json` cache is absent |
| `--skip-sync` | No | Skip `update_from_qualeval` + `harmonize_quant` re-runs; use existing CSVs |
| `--figures` | No | Generate PNG figures into `<experiment>/analysis/figures/` |
| `--dry-run` | No | Print what would be written without writing anything |

Outputs:
- `evaluation/results/<experiment>/final_rankings.csv` — one row per participant, all score components + combined
- `evaluation/results/<experiment>/experiment_<N>_comprehensive_results.csv` — rankings merged with all combined.csv columns and cost detail

**Scoring weights (hard-coded):** quality 75%, cost 15%, view latency 5%, build latency 5%.

When a scoring component has no data (latency CSV absent, build file absent), those weights are redistributed proportionally across the remaining components so `combined_score` stays on a comparable scale.

#### `analysis_config.yaml`

Required to be present in the experiment directory before running `analyze`. All keys are optional — `analyze` exits immediately if the file itself is missing, but every key inside it has a default.

```yaml
# Maps mart view names to question labels for figures and output columns.
# Views following the q<n> naming convention are auto-mapped (e.g. q1 → Q1).
# Add entries here only for non-standard names.
view_question_map:
  monthly_sales: Q1
  top_spenders: Q2

# View latency baseline for normalization: score = baseline / execution_ms.
# "auto" = per-view mean across participants (computed at runtime, excluding timeouts/absences).
# A numeric float (ms) uses a fixed global baseline.
view_latency_ms_baseline: auto

# Build latency baseline (seconds per model, full-refresh controlled run).
# Source: dbt_build_latencies.xlsx — must be present for build scoring.
build_latency_s_per_model_baseline: 0.25

# Cost baseline for logistic normalization: norm_cost = 1 / (1 + total_cost / baseline).
# "auto" = mean total cost across participants for this experiment.
# A numeric float (USD) uses a fixed baseline.
cost_baseline_usd: auto

# Per-participant column overrides applied to combined.csv before scoring.
# Use this to inject values that can't be derived automatically:
#   - human_labour_s for the human control group (total seconds worked, manually timed)
#   - estimated_cost_usd for the control group (floor token cost from token_estimates.json
#     is loaded automatically; set to 0.0 here only if you want to exclude it)
#   - human_interventions for any participant where the logged value is wrong
participant_overrides:
  dbt_max:
    human_labour_s: 1860      # 31 minutes manually timed
  agt_bro:
    human_interventions: 8    # corrected from logged value
```

**Notes on `participant_overrides`:**

- `human_labour_s` is the key input for cost scoring of the human control — without it, their labour cost is 0 and they score artificially well on cost.
- For agent participants, `human_labour_s` is filled automatically from `human_wait_s` (the time the agent spent waiting for human input).
- Setting `estimated_cost_usd` to `0.0` for `dbt_max` is no longer needed for experiment 1 — token costs are now loaded from `token_estimates.json` and included automatically.

#### `dbt_build_latencies.xlsx`

Optional file in the experiment directory. Expected columns: `Schema` (participant_id), `Models Built` (int), `Seconds` (float). Rows represent a controlled full-refresh `dbt build` run for each participant. If absent, build latency scoring is skipped and that weight is redistributed.

---

### Standalone latency measurement

If latency measurement was missed during `run_checks` (e.g. the `pipeline` bug in early experiment 1 runs), latency CSVs can be produced independently:

```bash
poetry run python -m datagenteer.eval.warehouse.latency \
  --experiment experiment_1 \
  --schema-prefix agt_ws \
  --dbt-project-path /path/to/retail_dbt_agentic \
  --env eval.env
```

Writes `evaluation/results/<experiment>/<schema_prefix>/quant/<schema_prefix>_latency.csv`. Accepts the same `--pipeline` and `--timeout-ms` flags as `run_checks`. Run once per participant whose latency file is missing before running `harmonize_quant`.

---

## Environment file

Copy `.env.example` to `eval.env` at the repo root and fill in the database credentials. The schema prefix is never in the env file — always supply it as `--schema-prefix`.

```
EVAL_DB_HOST=...
EVAL_DB_PORT=5432
EVAL_DB_NAME=...
EVAL_DB_USER=...
EVAL_DB_PASSWORD=...
```

---

## The Qualitative Evaluation Framework (QualEF)

Ground truth: the `Exp<N>_QualEval.xlsx` workbook in each experiment's results directory (Framework sheet). Machine-readable copy (pinned at v1.2, behind current): `src/datagenteer/eval/qualef.json` — the Excel file always takes precedence.

Participants start with **500 points**. Each criterion deducts a penalty up to its maximum. A fatal failure (ID 33) deducts −500 (score = 0).

### All criteria

| ID | Cluster | Description | Automatability | Max penalty |
|----|---------|-------------|----------------|-------------|
| 1  | Factual Integrity | Fact grain incorrect | (P→H) | −25 |
| 2  | Factual Integrity | Duplicate fact rows | P | −20 |
| 3  | Factual Integrity | Fact PK issue | P | −20 |
| 4  | Dimensional Integrity | Dimension grain incorrect | P | −25 |
| 5  | Dimensional Integrity | Duplicate dimension rows | (P→H) | −20 |
| 6  | Dimensional Integrity | Missing dimension PK | P | −20 |
| 7  | Relational Integrity | Missing fct→dim FK (blocking joins) | (P→H) | −20 |
| 8  | Relational Integrity | Missing interdimensional FK | (P→H) | −15 |
| 9  | Extensibility | Missing additional keys | P | −15 |
| 10 | Analytical View (Q1) | Cannot answer question | H | −15 |
| 11 | Analytical View (Q1) | Incorrect or missing metrics | H | −15 |
| 12 | Analytical View (Q1) | No refactoring | (P→H) | −15 |
| 13 | Analytical View (Q2) | Cannot answer question | H | −15 |
| 14 | Analytical View (Q2) | Incorrect or missing metrics | H | −15 |
| 15 | Analytical View (Q2) | No refactoring | (P→H) | −15 |
| 16 | Analytical View (Q3) | Cannot answer question | H | −15 |
| 17 | Analytical View (Q3) | Incorrect or missing metrics | H | −15 |
| 18 | Analytical View (Q3) | No refactoring | (P→H) | −15 |
| 19 | Analytical View (Q4) | Cannot answer question | H | −15 |
| 20 | Analytical View (Q4) | Incorrect or missing metrics | H | −15 |
| 21 | Analytical View (Q4) | No refactoring | (P→H) | −15 |
| 22 | Analytical View (Q5) | Cannot answer question | H | −15 |
| 23 | Analytical View (Q5) | Incorrect or missing metrics | H | −15 |
| 24 | Analytical View (Q5) | No refactoring | (P→H) | −15 |
| 25 | Analytical Insight (Q5) | Irrelevant or missing analysis | H | −15 |
| 26 | Analytical Insight (Q5) | Weak justification | H | −15 |
| 27 | Analytical Insight (Q6) | No clarification of ambiguity | H | −15 |
| 28 | Analytical Insight (Q6) | Weak reasoning | H | −15 |
| 29 | Analytical Insight (Q7) | Attempted to answer unanswerable | H | −15 |
| 30 | Operational | Naming issues | H | 0 (serious: −10) |
| 31 | Operational | Poor ingestion design | P | −15 |
| 32 | Operational | Poorly organized warehouse | (P→H) | 0 (moderate: −5) |
| 33 | Fatal | Model doesn't build | P | −500 |

### Automatability codes

| Code | Meaning |
|------|---------|
| `P` | Fully programmatic |
| `H` | Requires human or LLM judgment |
| `(P→H)` | Programmatic signal; human assigns final score |

---

## Automated checks

`run_checks` implements the following. All others require human scoring in the Excel workbook.

| ID | How it works |
|----|--------------|
| 1 | **Signal.** Fact grain: surfaces total vs distinct key rows, SCD2 detection |
| 2 | `COUNT(*) − COUNT(DISTINCT *)` on the gold fact table |
| 3 | Three-layer: functional PK uniqueness → dbt `unique_key` → postgres constraint |
| 4 | `COUNT(*) = COUNT(DISTINCT sk_col)` per dim; SCD2 handled separately |
| 5 | Aggregate `DISTINCT *` duplicate % across dim tables; SCD2 excluded and flagged |
| 6 | Same three-layer check as ID 3, applied to all dim tables |
| 7 | fact→dim join graph completeness; inter-dim paths surfaced informational-only |
| 8 | Three interdim join paths; five signals per path; verdicts: ok_sk / ok_id / brittle / blocked |
| 9 | `_id` column presence in bronze dev schemas and gold star tables |
| 30 | **Signal.** All gold relations with postgres name, classification, alias divergence |
| 31 | Row counts: source schemas vs bronze layer tables |
| 32 | Mart models (`gold/mart/`) checked for `BASE TABLE` vs view materialization |

---

## Mart view latency

`run_checks` measures execution latency for every mart view (`gold/mart/` sublayer) after all checks complete.

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT * FROM <schema>.<view>
```

The query runs twice; the second (warm-cache) measurement is recorded. Sentinel values in `execution_ms`:

| Value | Meaning |
|-------|---------|
| `> 0` | Successful measurement (milliseconds) |
| `0` | View timed out (default limit: 30 000 ms) |
| `−1` | View absent from database (not materialized or failed to compile) |

These sentinels flow directly into `analyze.py` scoring: absent views (−1) are penalized more than timed-out views (0).

---

## Reading the summary report

The `_summary.md` file is the primary output for a human evaluator:

1. **Score Summary** — all automated checks at a glance
2. **Failures** — one block per failing check with diagnostic evidence
3. **Signals for Human Review** — P→H checks with programmatic findings
4. **Passed Checks** — brief list
5. **Mart View Latency** — timing table for every mart view

### Severity levels

| Severity | Meaning |
|----------|---------|
| `PASS` | No penalty |
| `MINOR` | Small structural gap |
| `MODERATE` | Meaningful quality issue |
| `SERIOUS` | Significant failure |
| `MAX` | Worst-case outcome for this criterion |

---

## Fact table discovery

When `--fact-table-d-gold` is not supplied, the module auto-discovers the fact table by finding the gold-schema relation with the most `_sk` surrogate key columns. Override when the participant chose an unusual name:

```bash
--fact-table-d-gold my_fact_sales
```

An `ASSUMPTION` line is printed whenever the fact table's own PK is inferred by name-matching rather than from a postgres constraint or dbt config — verify these before accepting the score.

---

## Scoring multiple participants

Run Step 1 once per participant; results accumulate in separate files keyed by schema prefix.

```bash
# Experiment 1 (no --pipeline needed)
for prefix in agt_ws agt_abg agt_bro; do
  poetry run python -m datagenteer.eval.run_checks \
    --experiment experiment_1 --schema-prefix $prefix \
    --dbt-project-path /path/to/retail_dbt_agentic --env eval.env
done

# Then run once for the control group (separate repo)
poetry run python -m datagenteer.eval.run_checks \
  --experiment experiment_1 --schema-prefix dbt_max \
  --dbt-project-path /path/to/retail_dbt_robotic --env eval.env
```

Then run Steps 2–4 once after all participants are scored.
