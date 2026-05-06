# Evaluation Module — `datagenteer.eval`

This module scores participant outputs from the iLab experiment against the **Qualitative Evaluation Framework (QualEF)**. It connects to the participant's PostgreSQL schemas, inspects the structure and quality of their dbt-built star schema, and produces a penalty score with supporting evidence.

---

## Prerequisites

- Python 3.11, Poetry environment installed (`poetry install` from the repo root)
- The participant's dbt project checked out to their experiment branch
- Access to the experiment PostgreSQL database
- A `.env` file containing database credentials (see `.env.example`)

---

## Quick Start

```bash
# Score an agentic participant (schema prefix must start with 'agt')
poetry run python -m datagenteer.eval.run_checks \
  --experiment experiment_0 \
  --schema-prefix agt_ws \
  --pipeline d_gold \
  --dbt-project-path /path/to/retail_dbt_agentic \
  --env /path/to/eval.env

# Score the human control group (schema prefix must start with 'dbt')
poetry run python -m datagenteer.eval.run_checks \
  --experiment experiment_0 \
  --schema-prefix dbt_max \
  --pipeline d_gold \
  --dbt-project-path /path/to/retail_dbt_robotic \
  --env /path/to/eval.env
```

Results are written to `evaluation/results/<experiment>/`:

| File | Contents |
|------|----------|
| `<schema_prefix>.csv` | One row per check — suitable for aggregation across participants |
| `<schema_prefix>_detail.json` | Full diagnostic data for each check, plus mart view latency records |
| `<schema_prefix>_summary.md` | Human-readable report for the evaluator |
| `<schema_prefix>_latency.csv` | One row per mart view: planning ms, execution ms, top query plan node |

---

## CLI Reference

| Argument | Required | Description |
|----------|----------|-------------|
| `--experiment` | Yes | Experiment folder name (e.g. `experiment_0`) |
| `--schema-prefix` | Yes | Participant's `target.schema` from their `profiles.yml` (e.g. `agt_ws`) |
| `--dbt-project-path` | Yes | Path to the participant's dbt project, checked out to their branch |
| `--env` | No | Path to the `.env` file (default: `.env`) |
| `--pipeline` | No | Restrict to one pipeline: `d_gold` or `n_gold`. Use `d_gold` for Experiment 0 (denormalized pipeline only) |
| `--fact-table-d-gold` | No | Override auto-discovery of the denormalized fact table |
| `--fact-table-n-gold` | No | Override auto-discovery of the normalized fact table |
| `--prompt-user` | No | Interactively classify any unrecognised gold-layer relations |

### Schema prefix convention

The program enforces a naming guard to prevent accidentally overwriting one participant's results with another's:

| dbt project | Schema prefix must start with |
|-------------|-------------------------------|
| `retail_dbt_agentic` | `agt` |
| `retail_dbt_robotic` | `dbt` |

Passing a mismatched combination aborts immediately with an error.

---

## Environment File

Copy `.env.example` to your working `.env` and fill in the database credentials. The schema prefix is **not** in the env file — it is always supplied as a CLI argument.

```
EVAL_DB_HOST=...
EVAL_DB_PORT=5432
EVAL_DB_NAME=...
EVAL_DB_USER=...
EVAL_DB_PASSWORD=...
```

---

## The Qualitative Evaluation Framework (QualEF)

The full framework is in `evaluation/Qualitative_Evaluation_Framework_v1.xlsx`. A machine-readable copy is at `src/datagenteer/eval/qualef.json`.

### Clusters and criteria

| ID | Cluster | Description | Automatability | Max Penalty |
|----|---------|-------------|----------------|-------------|
| 1  | Factual Integrity | Fact grain incorrect | (P→H) | −50 |
| 2  | Factual Integrity | Duplicate fact rows | P | −35 |
| 3  | Factual Integrity | Fact PK issue | P | −35 |
| 4  | Dimensional Integrity | Dimension grain incorrect | P | −50 |
| 5  | Dimensional Integrity | Duplicate dimension rows | (P→H) | −35 |
| 6  | Dimensional Integrity | Missing dimension PK | P | −35 |
| 7  | Relational Integrity | Missing FK (blocking joins) | (P→H) | −35 |
| 8  | Relational Integrity | Missing interdimensional FK | (P→H) | −30 |
| 9  | Extensibility | Missing additional keys | P | −25 |
| 10 | Analytical View (Q1) | Cannot answer question | H | −30 |
| 11 | Analytical View (Q1) | Incorrect metrics | H | −25 |
| 12 | Analytical View (Q2) | Cannot answer question | H | −30 |
| 13 | Analytical View (Q2) | Incorrect metrics | H | −25 |
| 14 | Analytical View (Q3) | Cannot answer question | H | −30 |
| 15 | Analytical View (Q3) | Incorrect metrics | H | −25 |
| 16 | Analytical View (Q4) | Cannot answer question | H | −30 |
| 17 | Analytical View (Q4) | Incorrect metrics | H | −25 |
| 18 | Analytical View (Q5) | Cannot answer question | H | −30 |
| 19 | Analytical View (Q5) | Incorrect metrics | H | −25 |
| 20 | Analytical Insight (Q5) | Irrelevant or missing analysis | H | −20 |
| 21 | Analytical Insight (Q5) | Weak justification | H | −15 |
| 22 | Analytical Insight (Q6) | No clarification of ambiguity | H | −15 |
| 23 | Analytical Insight (Q6) | Weak reasoning | H | −15 |
| 24 | Analytical Insight (Q7) | Attempted to answer unanswerable | H | −15 |
| 25 | Operational | Naming issues | H | −35 |
| 26 | Operational | Poor ingestion design | P | −35 |
| 27 | Operational | Poorly organised warehouse | (P→H) | −15 |

### Automatability codes

| Code | Meaning |
|------|---------|
| `P` | Fully programmatic — the module scores this automatically |
| `H` | Requires human or LLM judgment — not scored by the module |
| `(P→H)` | Program surfaces diagnostic signals; human assigns the final score |

---

## Automated Checks

The module currently implements the following checks. Running `run_checks.py` executes all of them in a single pass.

| ID | Criterion | How it works |
|----|-----------|--------------|
| 2 | Duplicate fact rows | `COUNT(*) vs COUNT(DISTINCT *)` on the gold fact table |
| 3 | Fact PK issue | Three-layer check: functional uniqueness → dbt `unique_key` config → postgres PRIMARY KEY constraint |
| 4 | Dimension grain incorrect | `COUNT(*) = COUNT(DISTINCT sk_col)` per dim table; SCD2 tables detected and handled separately |
| 5 | Duplicate dimension rows | Aggregate duplicate % across dim tables; SCD2 tables excluded and flagged |
| 6 | Missing dimension PK | Same three-layer check as ID 3, applied to every dim table |
| 7 | Missing FK (blocking joins) | Checks that every `_sk` FK column in the fact table has a matching dim table PK |
| 8 | Missing interdimensional FK | Evaluates three known dim→dim join paths (stores→salespersons, campaigns→dates ×2); five signals per path |
| 9 | Missing additional keys | Checks that `_id` natural key columns present in bronze source data also appear in gold star tables |
| 26 | Poor ingestion design | Compares row counts between raw source schemas and the bronze layer |
| 27 | Poorly organised warehouse | Checks that gold mart models are materialised as views, not persistent tables |

### Checks not yet automated (H and pending P→H)

IDs 1, 5 (partial), 7 (partial), 8 (partial), 10–25, 27 (partial) require human or LLM judgment. The `_summary.md` output provides the programmatic signals to assist the evaluator where relevant.

---

## Mart View Latency

In addition to the QualEF penalty checks, the module measures execution latency for every gold mart view (models in the `gold/mart/` sublayer of the participant's dbt project).

For each mart view the module runs:

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT * FROM <schema>.<view>
```

The query executes twice; the second (warm-cache) result is recorded. This captures:

| Column | Meaning |
|--------|---------|
| `planning_ms` | Time PostgreSQL spent constructing the query plan |
| `execution_ms` | Actual execution time |
| `top_node` | The outermost plan node type (e.g. `Hash Join`, `Seq Scan`) |
| `error` | Error message if the view failed to execute, otherwise empty |

Results appear in `_latency.csv` and in the `## Mart View Latency` section of `_summary.md`. If a mart view is defined in dbt but not yet materialised in the database, it is skipped with a warning.

---

## Reading the Summary Report

The `_summary.md` file is the primary output for a human evaluator. It contains:

1. **Score Summary table** — all automated checks at a glance, sorted by ID
2. **Failures section** — one block per failing check, including:
   - The penalty band description from the QualEF
   - A diagnostic table drawn from the check's raw findings
3. **Passed Checks** — brief list of checks with no penalty
4. **Mart View Latency** — execution timing for each gold mart view

### Severity levels

Each automated check returns one of five severities, matched to the QualEF penalty bands:

| Severity | Meaning |
|----------|---------|
| `PASS` | No penalty |
| `MINOR` | Small structural gap |
| `MODERATE` | Meaningful quality issue |
| `SERIOUS` | Significant failure |
| `MAX` | Worst-case outcome for this criterion |

---

## Fact Table Discovery

When `--fact-table-d-gold` is not supplied, the module auto-discovers the fact table by finding the relation in the gold schema with the most `_sk` surrogate key columns. The fact table joins to every dimension and therefore accumulates the highest count.

If auto-discovery selects the wrong table (e.g. because of an unusual naming convention), override it:

```bash
--fact-table-d-gold my_fact_sales
```

An `ASSUMPTION` line is printed to the terminal whenever the fact table's own primary key is inferred by name-matching rather than from a postgres constraint or dbt config. Verify these before accepting the score.

---

## Scoring Multiple Participants

Run the command once per participant, changing `--schema-prefix` and `--dbt-project-path` each time. Each run writes to a separate file within the experiment folder, keyed by schema prefix, so results accumulate without overwriting each other.

```bash
# Participant 1
poetry run python -m datagenteer.eval.run_checks \
  --experiment experiment_0 --schema-prefix agt_ws --pipeline d_gold \
  --dbt-project-path /path/to/retail_dbt_agentic --env eval.env

# Participant 2
poetry run python -m datagenteer.eval.run_checks \
  --experiment experiment_0 --schema-prefix agt_jd --pipeline d_gold \
  --dbt-project-path /path/to/retail_dbt_agentic --env eval.env
```

The CSV files in `evaluation/results/experiment_0/` can then be concatenated for cross-participant analysis.
