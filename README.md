# iLab Project 6 — Agentic Data Engineering

> **Status: complete.** Experiments 0 and 1 have been run, scored and finalised. The
> code, task briefs, evaluation framework and scored results in this repository are the
> final deliverables; no further experiments are planned.

A research project measuring productivity gains from agentic AI on data warehouse tasks.
Three AI agent workflows and a human control group were each given the same task brief and
asked to extend a dbt retail warehouse. Their outputs were scored against a Qualitative
Evaluation Framework (QualEF) and combined with quantitative session metrics (duration,
tokens, cost, latency) to produce a single comparable score per participant.

---

## Headline results

**Experiment 0 — star schema refactoring** (design-from-scratch task)

| Rank | Participant | Workflow | Qual score /500 | Combined score |
|------|-------------|----------|-----------------|----------------|
| 1 | `agt_abg` | Supervised agent (baseline) | 329 | 0.551 |
| 2 | `agt_bro` | Guarded agent (guardrails) | 318 | 0.533 |
| 3 | `agt_ws` | Multi-agent | 319 | 0.528 |
| 4 | `dbt_max` | Human control | 185 | 0.243 |

**Experiment 1 — loyalty card integration** (extend-an-existing-schema task)

| Rank | Participant | Workflow | Qual score /500 | Combined score | Wall clock | Token cost | Total cost¹ |
|------|-------------|----------|-----------------|----------------|-----------|-----------|------------|
| 1 | `dbt_max` | Human control (Claude.ai assisted) | 472 | 0.791 | 7.3 h | $13.96 | $195.33 |
| 2 | `agt_bro` | Guarded agent | 373 | 0.746 | 6.7 min | $0.011 | $5.52 |
| 3 | `agt_ws` | Multi-agent | 289 | 0.586 | 29 min | $3.73 | $9.13 |
| 4 | `agt_abg` | Supervised agent | 300 | 0.575 | 2.6 h | $1.17 | $38.33 |

¹ Token cost plus human labour valued at $25/h (see `evaluation/results/experiment_1/analysis/costs.csv`).

**Interpretation.** The two experiments point in opposite directions, and that contrast is
the main finding:

- On **Experiment 0**, an open-ended design task with no prior schema to imitate, every
  agent workflow beat the human control by a wide margin on warehouse quality. The human
  run lost most of its points on Analytical Utility (−255 of −315 total penalty).
- On **Experiment 1**, a task of *extending* an existing, well-formed star schema, the
  human control (working with Claude.ai chat assistance) produced by far the best warehouse
  — 472/500, near-perfect — while the best agent scored 373. Agents lost points mainly on
  Analytical Utility again (Q3–Q7): they built the models but answered the business
  questions poorly or incompletely. The multi-agent run additionally lost 45 points on
  fact-grain integrity.
- Agents remain **one to two orders of magnitude cheaper and faster**. The guarded agent
  reached 79% of the human's quality score in 6.7 minutes for 1.1 cents of tokens, against
  7.3 hours of human labour.

Combined scores are **not comparable across experiments** — the normalisation and weighting
model changed between Experiment 0 and Experiment 1 (Exp 1 added a labour-cost term and a
median cost baseline). Compare within an experiment only.

Full scored outputs: `evaluation/results/experiment_<n>/`.

---

## Repository layout

```
iLab_Project6/
├── src/datagenteer/          # Unified Python package
│   ├── config/               # Shared settings (all three agents)
│   ├── metrics/              # Shared session metrics (M1–M13 format)
│   ├── tools/                # Shared and agent-specific tools (13 modules)
│   ├── agents/
│   │   ├── baseline/         # Supervised agent: LangChain ReAct
│   │   ├── multi/            # Multi-agent: LangGraph Architect→Developer→Analyst
│   │   └── guardrails/       # Guarded agent: structured pipeline with SQL guardrails
│   ├── eval/                 # Evaluation pipeline (run_checks, analyze, etc.)
│   └── data/                 # Synthetic data generation (built for Experiment 2)
├── evaluation/
│   ├── QualEF/               # Qualitative Evaluation Framework (v1-5)
│   └── results/              # Per-experiment scored outputs and figures
├── experiments/              # Task briefs and metrics config per experiment
├── analysis/                 # Per-experiment analysis notebooks and penalty rollups
├── Business_Questions/       # Analytical questions given to participants
├── data/                     # Raw CSV source data
├── postgres_setup/           # Docker Compose + SQL loading scripts
└── tests/                    # pytest suite (395 eval tests + agent smoke tests)
```

The two dbt repos that hold participant outputs live **outside** this repo. Each
participant's run is a branch off `main`.

| Repo | Group |
|------|-------|
| [retail_dbt_agentic](https://github.com/benedict-brunker/retail_dbt_agentic) | Experimental (agents) |
| [retail_dbt_robotic](https://github.com/benedict-brunker/retail_dbt_robotic) | Control (human) |

---

## Experiments

| # | Name | Status | Task |
|---|------|--------|------|
| 0 | Star schema refactoring | **Complete** | Refactor a flat denormalized table into a star schema; answer 3 analytical questions |
| 1 | Loyalty card integration | **Complete** | Integrate two new loyalty card sources into the existing normalized star schema; answer 7 analytical questions |
| 2 | SCD tracking | **Designed, not run** | Ingest a Q1 2025 CRM re-export with changed customer attributes; implement SCD Type 2 via dbt snapshots |

Task briefs: `experiments/experiment_<n>/`. Business questions: `Business_Questions/`.

Experiment 2 was scoped but not executed before the project closed. The synthetic data
generator built for it (`src/datagenteer/data/`) is complete and documented in
[`src/datagenteer/data/README.md`](src/datagenteer/data/README.md); the 2024/2025 source
CSVs, task brief and QualEF criteria extension were never produced. Anyone picking this up
would start there.

### Participants

| ID | Workflow | Description |
|----|----------|-------------|
| `agt_abg` | Supervised agent | LangChain ReAct single agent, interactive multi-turn, human approves edits |
| `agt_ws` | Multi-agent | LangGraph Architect → Developer → Analyst with human-in-the-loop gates |
| `agt_bro` | Guarded agent | Non-agentic structured pipeline with SQL validation guardrails |
| `dbt_max` | Human control | Data engineer working by hand (Exp 1: with Claude.ai chat assistance) |

---

## Setup

**Prerequisites**: Python 3.11, [Poetry](https://python-poetry.org/), Docker (for PostgreSQL), an OpenAI API key.

```bash
# Install all dependencies (agents + eval + data generators)
poetry install

# Copy and fill in credentials
cp .env.example .env
# Edit .env: set PG_*, OPENAI_API_KEY, DBT_PROJECT_DIR

# Copy database credentials for the eval pipeline (obtain from SharePoint: Documents/secrets/eval.env)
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

All three agents are installed as part of the root `datagenteer` package via `poetry install`.
They share a unified `datagenteer.config.settings` object and produce session metrics in an
identical M1–M13 format, which is what makes the cross-workflow comparison possible.

| Agent | CLI entry point | Architecture |
|-------|----------------|--------------|
| Baseline (supervised) | `datagenteer-baseline` | LangChain ReAct, interactive multi-turn, 14 tools |
| Multi-agent | `datagenteer-multi` | LangGraph: Architect → Developer → Analyst graph |
| Guardrails (guarded) | `datagenteer-guardrails [--request "..."]` | Non-agentic pipeline: classify → generate SQL → validate → execute |

The multi-agent system also exposes a FastAPI/WebSocket server:

```bash
uvicorn datagenteer.agents.multi.server:app --reload --port 8000
```

All agents read configuration from environment variables (see `.env.example`). The key variables are:

| Variable | Purpose |
|----------|---------|
| `OPENAI_API_KEY` | OpenAI API key |
| `OPENAI_MODEL` | Model name (default: `gpt-4o-mini`) |
| `PG_HOST`, `PG_PORT`, `PG_USER`, `PG_PASSWORD`, `PG_DBNAME` | PostgreSQL connection |
| `DBT_PROJECT_DIR` | Absolute path to the `retail_dbt_agentic` repo |
| `DB_SCHEMA_PREFIX` | Per-participant schema prefix (e.g. `agt_ws`, `agt_abg`) |
| `DBT_WORKING_BRANCH` | Git branch the baseline agent is allowed to write to |
| `DBT_PROTECTED_BRANCHES` | Branches the git guard refuses to write to (default `main,master`) |

---

## Evaluation pipeline

The `datagenteer.eval` module scores participant outputs against QualEF. Of the 33 QualEF
criteria, IDs 1–9 and 30–32 are checked programmatically, IDs 10–29 require human judgement
in the QualEval workbook, and ID 33 (model doesn't build) is fatal. Participants start at
500 points and accrue penalties.

Four steps per experiment:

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
  --env eval.env --skip-sync --dry-run
```

Full CLI reference and scoring methodology: [`evaluation/README.md`](evaluation/README.md)

> **Caution**: `analyze` without `--dry-run` overwrites `final_rankings.csv`. Both
> experiments are finalised, so always pass `--skip-sync --dry-run` when re-running.

Workflow-to-prefix mapping: `multiagent→agt_ws`, `baseline→agt_abg`, `harnessed→agt_bro`,
`control→dbt_*`. Excel sheets must be named `exp<N>_<workflow>`.

---

## Where the results live

| Artefact | Path |
|----------|------|
| Final rankings | `evaluation/results/experiment_<n>/final_rankings.csv` |
| Qual + quant merged | `evaluation/results/experiment_<n>/experiment_<n>_combined.csv` |
| Per-criterion penalties | `evaluation/results/experiment_<n>/QualEvalMerged.csv` |
| Harmonization decisions and caveats | `evaluation/results/experiment_<n>/experiment_<n>_harmonization_notes.md` |
| View / build latency | `evaluation/results/experiment_<n>/*_latency.csv` |
| Figures | `evaluation/results/experiment_<n>/analysis/figures/` |
| Analysis notebooks | `analysis/experiment_<n>/` |

Per-participant raw check output and session metrics sit under
`evaluation/results/experiment_<n>/<participant_id>/`. **Session metric files are
gitignored** (`*session*`) and were copied between machines by hand, so a fresh clone will
have the scored outputs but not every raw session log.

---

## Limitations

- **n = 1 per cell.** Each workflow ran once per experiment. Differences of a few QualEF
  points are noise; only the large gaps should be read as signal.
- **Two experiments, opposite results.** Experiment 0 favoured agents, Experiment 1 favoured
  the human. Two data points do not separate "task type" from "the human got better at the
  task" or "the human had AI assistance in Exp 1 and not Exp 0".
- **Human control quant data is estimated.** In Experiment 0 only a manual 31-minute
  labour timing was captured. In Experiment 1 tokens and cost are floor estimates derived
  from a Claude.ai conversation export (ceiling estimate: 7.2M tokens / $22.85), and exclude
  attachment content and server-side tool definitions.

---

## Authors

Benedict Brunker, Alison Barbosa Guzman, Alistair Schillert, Max Chew, Britney Odria, Weishu Sun — UTS iLab, 2026.
