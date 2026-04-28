# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository overview

This is an agentic data warehouse (DWH) evolution system. It contains two separate agent implementations that interact with a PostgreSQL warehouse via a dbt project (`retail_dbt_agentic/`):

- **`baseline_agent/`** — A single LangChain agent (ReAct-style) that autonomously inspects, modifies, and validates dbt models. Uses its own Poetry environment (`baseline_agent/pyproject.toml`).
- **`multi_agent/`** — A LangGraph multi-agent system (Architect → Developer → Analyst) with human-in-the-loop approval gates. Uses the root Poetry environment (`pyproject.toml`).
- **`src/datagenteer/eval/`** — Evaluation module for scoring agent experiment runs against the QualEF criteria (see below).
- **`retail_dbt_agentic/`** — Reference dbt project with a medallion architecture: `normalized/` and `denormalized/` pipelines, each with bronze → silver → gold layers. Included here so the evaluator can read the reference schema. Actual experiment runs live in external repos.
- **`evaluation/`** — `Qualitative_Evaluation_Framework_v1.xlsx` — the QualEF. The `Framework` sheet lists every scored failure condition with penalty bands and an `Automatability` column: `P` (programmatic), `H` (human judgment), `(P->H)` (program surfaces signal, human scores).
- **`experiment_briefs/`** — Task definitions given to agents during experiments (e.g. `experiment_0.txt`). Each experiment run is housed on its own git branch of the external agent repo.

Both agent systems require Python `>=3.11,<3.12` and an OpenAI API key.

## Environment setup

### Multi-agent system (root)

```bash
poetry install
poetry shell
```

Required `.env` at repo root:
```
OPENAI_API_KEY=...
DB_URI=postgresql+psycopg2://postgres:ilab@localhost:5433/iLab
OPENAI_MODEL_NAME=gpt-4-turbo
```

### Baseline agent

```bash
cd baseline_agent
poetry install
poetry shell
```

Required `.env` inside `baseline_agent/`:
```
OPENAI_API_KEY=...
POSTGRES_URI=postgresql+psycopg://user:password@host:port/database
DBT_PROJECT_PATH=/absolute/path/to/retail_dbt_agentic
```

### dbt project

A `profiles.yml` must exist at `retail_dbt_agentic/` or `~/.dbt/` — it is not committed. Default target schema is `agt_ws`, port `5433`.

```bash
cd retail_dbt_agentic
dbt seed    # load CSV seed data
dbt build   # build all models
```

Note: `fact_sales_normalized.csv` and `fact_sales_denormalized.csv` are not in the repo — obtain from team shared storage.

## Running the agents

**Multi-agent CLI:**
```bash
python -m multi_agent.main
```

**Baseline agent CLI:**
```bash
cd baseline_agent
python -m app.cli.baseline_agent_chat_cli
```

## Running tests (baseline agent)

```bash
cd baseline_agent
pytest app/tests/
# Run a single test file:
pytest app/tests/test_dbt_read_tools.py
```

## Architecture

### Multi-agent graph (`multi_agent/`)

The graph is assembled in `multi_agent/graph.py`. `AgentState` (defined in `multi_agent/state.py`) is the shared TypedDict that flows through every node:

- `messages` — full conversation/tool-call history (LangGraph `add_messages` reducer)
- `pending_file_changes` — file edits queued by Architect, consumed by Developer
- `dbt_error_log` — raw stdout/stderr from the last `dbt build`, read by Analyst routing
- `revision_count` — stalemate guard counter (aborts at ≥3 failures)
- `route_to` — explicit delegation signal set by Architect (`"analyst"` or `"developer"`)

**Agent responsibilities:**
- **Architect** — interprets user requests, calls `propose_sql_plan` or emits `<FILE_CHANGES>` blocks, delegates via `<DELEGATE>analyst</DELEGATE>`
- **Developer** — receives `pending_file_changes` from state, uses `write_sql_file` to apply them
- **Analyst** — runs `dbt build --select`, captures logs into `dbt_error_log`, routes failures back to Developer

**Safety layers** (in order):
1. Architect-level interception of dbt CLI / file path references in `propose_sql_plan`
2. Deterministic pre-checks in `qa_review_node` (keyword prefix, schema qualification, no DROP/TRUNCATE)
3. LLM QA validation (`gpt-4o-mini` DBA persona)
4. Human approval gate for SQL execution and file changes
5. Melt-down guards aborting to `stalemate` after >12 consecutive tool calls or ≥3 revision failures

### Baseline agent (`baseline_agent/`)

A single LangChain `create_agent` instance with a detailed system prompt (`baseline_agent/app/agents/baseline_agent.py`). Tool list is assembled in `baseline_agent/app/tools/core/baseline_toolkit.py` — it combines LangChain's standard `SQLDatabaseToolkit` with custom dbt tools.

The agent enforces change-management rules via its system prompt: always check branch safety before writes, preview before applying, never use INSERT/UPDATE/DELETE/DROP/ALTER directly.

### dbt project (`retail_dbt_agentic/`)

Medallion architecture with two parallel pipelines:
- `models/normalized/` — bronze → silver → gold (fact/dim tables prefixed `b_`, `s_`, `g_`)
- `models/denormalized/` — bronze → gold (fact/dim tables with `d_` / `dim_` / `fact_` prefixes)

The custom macro `macros/generate_schema_name.sql` overrides dbt's default schema naming. In non-prod targets, actual postgres schemas are `{target.schema}_{custom_schema_name}` — e.g. with `target.schema=agt_ws`, the six schemas are `agt_ws_d_bronze`, `agt_ws_d_silver`, `agt_ws_d_gold`, `agt_ws_n_bronze`, `agt_ws_n_silver`, `agt_ws_n_gold`. The `target.schema` value comes from the developer's `profiles.yml` and is the key user input for the evaluator.

**Critical — dbt model filenames ≠ postgres table names.** Many models have `alias` configs that determine the actual relation name in postgres. Key examples:
- `b_sales_denorm.sql` → postgres table `sales_denormalized` (in `*_d_bronze`)
- `b_sales_norm.sql` → postgres table `sales` (in `*_n_bronze`)
- All other normalized bronze models (`b_campaigns.sql` etc.) → alias drops the `b_` prefix: `campaigns`, `customers`, `dates`, `products`, `salespersons`, `stores`
- `g_fct_sales.sql` → postgres table `sales` (in `*_n_gold`)
- `fact_sales.sql` → no alias, materialized as a **VIEW** (not a table) in `*_d_gold`

Always check the `config(alias=...)` block in a model file before assuming the postgres relation name.

Sources are defined in `models/sources.yml`. Raw source schemas (`bronze_denormalized`, `bronze_normalized`) are fixed — they are not prefixed by `target.schema`.

## Experiment structure

Experiments are defined as plain-text task briefs in `experiment_briefs/`. Each brief specifies:
- Which dbt model paths the agent may read/write
- The task to accomplish
- A completion signal (commit message header, e.g. `"EXPERIMENT 0 - COMPLETED"`)
- Explicit prohibitions (no merges, no PRs, no direct writes to protected branches)

Experiment 0 targets the **denormalized pipeline** (`models/denormalized/`). When running evaluations against experiment 0 results, pass `--pipeline d_gold` to restrict checks to that track.

## Evaluation module (`src/datagenteer/eval/`)

The goal is to automate scoring of agent experiment runs against the QualEF. Each check corresponds to one QualEF failure ID and returns a `CheckResult` with a penalty score, severity level, and supporting detail.

### Running checks

The eval module requires `PYTHONPATH=src` since it is not installed as a package. Always run from the repo root via `poetry run`:

```bash
# Copy and fill in connection details
cp src/datagenteer/eval/.env.example src/datagenteer/eval/.env

# Run all implemented checks
PYTHONPATH=src poetry run python -m datagenteer.eval.run_checks

# Restrict to one pipeline (e.g. for experiment 0)
PYTHONPATH=src poetry run python -m datagenteer.eval.run_checks --pipeline d_gold --env src/datagenteer/eval/.env
```

### Environment variables

The eval module uses an `EVAL_` prefix on all env vars to avoid collision with agent env vars (`DB_URI`, `POSTGRES_URI`, `OPENAI_API_KEY` etc.):

```
EVAL_DB_HOST, EVAL_DB_PORT, EVAL_DB_NAME, EVAL_DB_USER, EVAL_DB_PASSWORD
EVAL_DEV_SCHEMA_PREFIX   ← the target.schema value from the evaluated developer's profiles.yml
```

### Dependencies

`psycopg2` and `python-dotenv` are already available as transitive dependencies of the root environment — do not `poetry add` them again.

### Implemented checks

| File | QualEF ID | Criterion | Method |
|------|-----------|-----------|--------|
| `checks/id31_ingestion.py` | 31 | Poor ingestion design | Compares row counts: source schemas → bronze layer tables |
| `checks/id02_duplicates.py` | 2 | Duplicate fact rows | `COUNT(*) - COUNT(DISTINCT *)` on gold fact table(s); secondary PK duplicate check (informational only — feeds ID 3 scoring) |

### Adding a new check

1. Create `src/datagenteer/eval/checks/id<N>_<name>.py`
2. Implement a `run(config: EvalConfig, conn) -> CheckResult` function
3. Import and call it in `run_checks.py`

The `CheckResult.detail` dict is free-form — put whatever supporting data a human reviewer would need to understand the score.

### Key design decisions

- **ID 31 counts `raw_sales` twice** — once for the denormalized pipeline (source: `bronze_denormalized.raw_sales`) and once for the normalized pipeline (source: `bronze_normalized.raw_sales`). These are treated as separate ingestion paths, so the total source row count is not the number of unique raw records.
- **ID 2 scores worst-case across pipelines** — if only one pipeline was touched in the experiment, pass `pipelines=["d_gold"]` (or `"n_gold"`) to `id02_duplicates.run()` to avoid penalising an untouched pipeline.
- **`fact_sales` in `d_gold` is a VIEW** — `DISTINCT *` and `COUNT(*)` work correctly on views; no special handling needed.
