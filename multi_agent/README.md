# Multi-Agent DWH Evolution System

## Overview

A LangGraph-powered multi-agent system that automates Kimball star schema evolution in a PostgreSQL data warehouse — from planning DDL changes to writing dbt models and validating builds, all with human-in-the-loop approval gates.

**Three agents, three responsibilities:**

| Agent | Responsibility |
|---|---|
| **Architect** | Translates natural-language evolution requests into SQL plans or dbt file change instructions, enforcing Kimball naming conventions and schema boundaries. |
| **Developer** | Receives queued file changes from the Architect and surgically edits dbt model SQL files without breaking existing column contracts. |
| **Analyst** | Executes targeted `dbt build --select` commands, captures build logs, and routes failures back to the Developer for repair. |

---

## Prerequisites

- Python 3.12+
- PostgreSQL (local or remote; default port 5433)
- OpenAI API key
- `dbt-core` + `dbt-postgres`

---

## Project Structure

```
agentic_data_warehouse/
├── multi_agent/
│   ├── main.py                  # CLI entry point
│   ├── graph.py                 # LangGraph graph assembly & routing
│   ├── state.py                 # Shared AgentState TypedDict
│   ├── utils.py                 # invoke_with_retry helper
│   ├── agents/
│   │   ├── architect.py         # Architect agent node
│   │   ├── developer.py         # Developer agent node
│   │   └── analyst.py           # Analyst agent node
│   └── tools/
│       ├── db_scanner.py        # get_schema — live PostgreSQL schema discovery
│       ├── sql_executor.py      # propose_sql_plan, run_select_query, execute_sql_batch
│       ├── file_editor.py       # list_sql_files, read_sql_file, write_sql_file
│       └── project_context.py   # get_project_context, get_source_config (dbt lineage)
├── retail_dbt_agentic/          # dbt project (models, seeds, tests)
│   ├── dbt_project.yml
│   ├── models/
│   │   ├── normalized/          # Normalized pipeline (bronze → silver → gold)
│   │   └── denormalized/        # Denormalized pipeline
│   └── seeds/                   # CSV seed data
├── .env                         # Local environment variables (not committed)
├── requirements.txt
└── README.md
```

---

## Setup

### 1. Clone and checkout

```bash
git clone https://github.com/benedict-brunker/iLab_Project6.git
cd iLab_Project6
git checkout weishu-multi-agent
```

### 2. Create virtual environment

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS/Linux
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

```bash
cp .env.example .env
# Edit .env with your actual values
```

Required variables:

| Variable | Description | Default |
|---|---|---|
| `OPENAI_API_KEY` | Your OpenAI API key | *(required)* |
| `OPENAI_MODEL_NAME` | Model used by Architect and Developer agents | `gpt-4-turbo` |
| `DB_URI` | PostgreSQL connection string | `postgresql+psycopg2://postgres:ilab@localhost:5433/iLab` |

### 5. Setup dbt project

`retail_dbt_agentic/` is the companion dbt project that manages all warehouse model definitions. It is included in this repository.

You must create a `profiles.yml` in `retail_dbt_agentic/` (or in `~/.dbt/`) so dbt can connect to your database:

```yaml
retail_dbt_agentic:
  target: dev
  outputs:
    dev:
      type: postgres
      host: localhost
      port: 5433
      user: postgres
      pass: your_password
      dbname: iLab
      schema: agt_ws
      threads: 4
```

> **Note:** `profiles.yml` contains credentials and must not be committed to version control.

### 6. Initialize database

Load seed reference data and build the initial models:

```bash
cd retail_dbt_agentic

# Load seed CSVs into the database
dbt seed

# Build all models
dbt build
```

> **Important:** Two large fact-table seed files — `fact_sales_normalized.csv` and `fact_sales_denormalized.csv` — are not included in this repository due to size. Obtain them from the team's shared storage and place them under `retail_dbt_agentic/seeds/` before running `dbt seed`.

---

## Usage

```bash
python -m multi_agent.main
```

The system starts an interactive CLI session routed to the Architect Agent. Example requests:

```
You: Add a customer_tier column (TEXT) to the customers dimension across all pipeline layers.

You: Run a health check on the normalized pipeline and fix any dbt build errors.

You: Show me total sales by product category for the last quarter using the gold layer.
```

Type `exit` or `quit` to end the session. Press `Ctrl+C` to interrupt at any time.

---

## Architecture

### Agent Flow

```
START → Architect ──(propose SQL)──► QA Review ──(approved)──► Human Approval ──► Execute SQL → Architect → END
            │                            │(rejected)                │(rejected)
            │                            └──────────────────────────► Architect (retry, max 3)
            │
            ├──(FILE_CHANGES)──► Human File Review ──► Developer ──► Analyst ──► Architect → END
            │                                                             │(build failed, < 3 retries)
            │                                                             └──► Developer (repair loop)
            │
            └──(<DELEGATE>analyst)──► Analyst ──► Architect → END
```

### Five-Layer Safety Mechanism

1. **Architect-level interception** — catches dbt CLI commands or file path references smuggled into `propose_sql_plan` before they leave the node.
2. **QA Review (deterministic pre-check)** — validates SQL keyword prefixes, schema qualification, and blocks destructive DDL (`DROP`, `TRUNCATE`) without calling an LLM.
3. **QA Review (LLM validation)** — a `gpt-4o-mini` DBA persona checks PostgreSQL dialect correctness for anything that passes the pre-check.
4. **Human approval gates** — both SQL execution plans and dbt file changes require explicit `y` confirmation from the operator before any write occurs.
5. **Melt-down guards** — each agent node tracks consecutive tool calls and aborts to a `stalemate` terminal state after 5 back-to-back calls or 3 failed revision attempts.
