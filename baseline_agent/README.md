# Baseline DWH Evolution

## Overview

This project implements a **baseline single-agent system** designed to interact with a PostgreSQL data warehouse and its dbt project.

The agent can:
- inspect warehouse schemas, tables, and columns
- read dbt models and project configuration
- create and modify dbt models
- create new dbt folders and files
- validate transformations using `dbt compile` and `dbt build`
- generate SQL queries for inspection and validation without directly modifying warehouse tables

The purpose of this baseline agent is to provide a **simple, minimally constrained reference implementation** for evaluating how effectively a single LLM agent can perform data warehouse development tasks using dbt as the primary transformation layer.

The agent is intentionally designed to remain flexible and autonomous, relying on available tools rather than a predefined workflow.

---

## Core Capabilities

### Warehouse inspection
- discover schemas, tables, views, and columns
- inspect table structure
- validate transformation results using SQL queries
- explore relationships between tables

### dbt project inspection
- list dbt project files
- read model SQL and YAML configuration
- inspect model lineage and dependencies
- inspect dbt sources and references

### dbt model development
- edit existing dbt models
- create new dbt model files
- create folders inside the dbt project structure
- preview file changes before applying them

### dbt validation
- run `dbt compile`
- run `dbt build`
- compile specific models for faster feedback

### SQL reasoning support
- propose SQL change plans for explanation purposes
- inspect warehouse state without directly modifying tables

---

## Project Structure

```
baseline_agent/
│
├── app/
│ ├── agents/
│ │ └── baseline_agent.py
│
│ ├── cli/
│ │ └── baseline_agent_chat_cli.py
│
│ ├── config/
│ │ ├── load_env_vars.py
│ │ └── postgres_connection.py
│
│ ├── metrics/
│ │ └── baseline_metrics.py
│
│ ├── tools/
│ │ ├── core/
│ │ │ ├── baseline_toolkit.py
│ │ │ ├── dbt_context_tools.py
│ │ │ ├── dbt_edit_tools.py
│ │ │ ├── dbt_git_guard.py
│ │ │ ├── dbt_read_tools.py
│ │ │ ├── dbt_run_tools.py
│ │ │ └── warehouse_map.py
│ │ │
│ │ ├── optional/
│ │ │ └── sql_validation_tools.py
│ 
├── .env.example
├── pyproject.toml
├── poetry.lock
└── README.md
```
---

## Requirements

### System requirements

- Python >= 3.11, < 3.12
- PostgreSQL database
- dbt project configured for PostgreSQL
- OpenAI API key

### Python dependencies

All dependencies are defined in `pyproject.toml`.

### dbt requirements

The agent expects access to a working dbt project with:

- a valid `dbt_project.yml`
- a configured `profiles.yml`
- connection to a PostgreSQL warehouse

Environment variable required:

```bash
OPENAI_API_KEY=your_api_key
POSTGRES_URI=postgresql+psycopg://user:password@host:port/database
DBT_PROJECT_PATH=/absolute/path/to/dbt/project
```
---

## Installation

### 1. Install Python environment

This project uses **Poetry** to manage dependencies and the virtual environment.

#### Install dependencies
```bash
poetry install
```
#### Activate the environment
```
poetry shell
```

### 2. Configure environment variables

Create a local ```.env``` file from the template:
``` bash
cp .env.example .env
```

Fill in the required values:
``` bash
OPENAI_API_KEY
POSTGRES_URI
DBT_PROJECT_PATH
```

Explanation
```
| Variable         | Purpose                                             |
| ---------------- | --------------------------------------------------- |
| OPENAI_API_KEY   | authenticates the LLM used by the agent             |
| POSTGRES_URI     | connection string for the warehouse                 |
| DBT_PROJECT_PATH | local path to the dbt project the agent will modify |

```
The ```.env``` file contains local configuration and secrets and is not committed to the repository.

---

## Running the Agent

Start the CLI interface:
```bash
python -m app.cli.baseline_agent_chat_cli
```

---

## Tooling Overview

### Warehouse tools
```
| Tool          | Purpose                              |
| ------------- | ------------------------------------ |
| warehouse_map | inspect schemas, tables, and columns |
```
<br>
```
### dbt read tools
| Tool                   | Purpose                    |
| ---------------------- | -------------------------- |
| dbt_repo_map           | list dbt project files     |
| read_dbt_file          | read SQL or YAML files     |
| get_dbt_model_context  | inspect model lineage      |
| get_dbt_source_context | inspect source definitions |
```
<br>
```
### dbt edit tools
| Tool                      | Purpose                                  |
| ------------------------- | ---------------------------------------- |
| preview_dbt_file_change   | preview modifications to existing models |
| apply_dbt_file_change     | apply approved modifications             |
| preview_dbt_file_creation | preview new model creation               |
| create_dbt_file           | create new dbt models and folders        |
```
<br>
```
### dbt execution tools
| Tool            | Purpose                  |
| --------------- | ------------------------ |
| run_dbt_compile | validate SQL compilation |
| run_dbt_build   | build dbt models         |
```
<br>
```
### safety tools
| Tool                  | Purpose                  |
| --------------------- | ------------------------ |
| get_dbt_git_status    | inspect repository state |
| can_apply_dbt_changes | verify safe branch       |
```
<br>
```
### optional tools
| Tool                    | Purpose                      |
| ----------------------- | ---------------------------- |
| preview_sql_change_plan | reason about SQL DDL changes |
```
---

## Design Principles

This baseline agent is intended as a reference implementation for experimentation and comparison with more structured or multi-agent approaches.

It prioritises simplicity, transparency, and controllability over rigid orchestration.

