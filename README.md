# iLab Project 6 — Agentic Data Engineering

A research project measuring productivity gains from agentic AI on data warehouse tasks. AI agents (and a human control group) extend a dbt retail warehouse according to a task brief; their outputs are scored against a Qualitative Evaluation Framework (QualEF).

---

## Repository layout

```
iLab_Project6/
├── src/datagenteer/          # Python package (eval module, data generators)
│   ├── eval/                 # Evaluation pipeline (run_checks, analyze, etc.)
│   └── data/                 # Synthetic data generation for Experiment 2
├── evaluation/
│   ├── QualEF/               # Qualitative Evaluation Framework workbooks
│   └── results/              # Per-experiment scored outputs
├── experiments/              # Task briefs and metrics config per experiment
├── Business_Questions/       # Analytical questions given to participants
├── data/                     # Raw CSV source data (Exp 0/1 flat layout)
├── postgres_setup/           # Docker Compose + SQL loading scripts
├── baseline_agent/           # Single-agent (LangChain ReAct) implementation
├── multi_agent/              # Multi-agent (LangGraph) implementation
└── tests/                    # pytest suite
```

The two dbt repos that hold participant outputs live **outside** this repo:

| Repo | Group |
|------|-------|
| <a href=https://github.com/benedict-brunker/retail_dbt_agentic>retail_dbt_agentic<\a>|  | Experimental (agents) |
| <a href=https://github.com/benedict-brunker/retail_dbt_robotic> | Control (human) |

---

## Experiments

| # | Name | Status | Task |
|---|------|--------|------|
| 0 | Star schema refactoring | **Complete** | Refactor a flat denormalized table into a star schema; answer 3 analytical questions |
| 1 | Loyalty card integration | **Complete** | Integrate two new loyalty card sources into the existing normalized star schema; answer 7 analytical questions |
| 2 | SCD tracking | Planned | Ingest a Q1 2025 CRM re-export with changed customer attributes; implement SCD Type 2 via dbt snapshots |

Task briefs: `experiments/experiment_<n>/`

---

## Evaluation pipeline

The `datagenteer.eval` module scores participant outputs against QualEF. Four steps per experiment:

```bash
# 1. Run automated checks (one run per participant)
poetry run python -m datagenteer.eval.run_checks \
  --experiment experiment_1 \
  --schema-prefix agt_ws \
  --pipeline n_gold \
  --dbt-project-path /path/to/retail_dbt_agentic \
  --env eval.env

# 2. After human scoring in the QualEval Excel workbook:
poetry run python -m datagenteer.eval.update_from_qualeval \
  --experiment experiment_1

# 3. Merge qual scores with quantitative session metrics:
poetry run python -m datagenteer.eval.harmonize_quant \
  --experiment experiment_1

# 4. Compute normalized scores and write final rankings:
poetry run python -m datagenteer.eval.analyze \
  --experiment experiment_1 \
  --dbt-project-path /path/to/retail_dbt_agentic \
  --env eval.env
```

Full CLI reference and scoring methodology: [`evaluation/README.md`](evaluation/README.md)

> **Caution**: `analyze` without `--dry-run` overwrites `final_rankings.csv`. For finalized experiments (Experiment 0), always pass `--skip-sync --dry-run`.

---

## Setup

**Prerequisites**: Python 3.11, [Poetry](https://python-poetry.org/), Docker (for PostgreSQL), access to the GCP experiment database.

```bash
# Install dependencies
poetry install

# Copy database credentials (obtain from SharePoint: Documents/secrets/eval.env)
cp /path/to/eval.env ./eval.env

# Run tests
poetry run pytest
```

### PostgreSQL (local)

```bash
cd postgres_setup
docker compose up -d
```

See [`postgres_setup/README.md`](postgres_setup/README.md) for loading source data.

---

## Agent implementations

Both agents require Python `>=3.11,<3.12`, an OpenAI API key, and PostgreSQL on port 5433.

| Agent | Entry point | Notes |
|-------|-------------|-------|
| Baseline (single-agent) | `python -m app.cli.baseline_agent_chat_cli` | Own Poetry env: `baseline_agent/` |
| Multi-agent | `python -m multi_agent.main` | Root Poetry env; LangGraph Architect → Developer → Analyst graph |

See [`baseline_agent/README.md`](baseline_agent/README.md) and [`multi_agent/README.md`](multi_agent/README.md) for configuration details.

---

## Experiment 0 results (final)

| Participant | Group | Qual score | Notes |
|-------------|-------|-----------|-------|
| `agt_abg` | Agent (baseline) | 329 | 3.4 h, 12.6M tokens, $1.92 |
| `agt_ws` | Agent (multi-agent) | 319 | 4 sessions × 24 min, $8.68 |
| `agt_bro` | Agent (harnessed) | 318 | 5.2 min |
| `dbt_max` | Control (human) | 175 | — |

Combined output: `evaluation/results/experiment_0/experiment_0_combined.csv`
