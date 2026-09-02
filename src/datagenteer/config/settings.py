"""
settings.py — Unified configuration for all three agent systems.

Reads from a .env file (loaded by dotenv) or environment variables.
All three agents share this Settings object; each agent uses the subset
of fields it needs.

Env var reference:
  DB:       PG_USER, PG_PASSWORD, PG_HOST, PG_PORT, PG_DBNAME
            PG_URI (optional override — skips building from PG_* vars)
  dbt:      DBT_PROJECT_DIR, DBT_WRAPPER
            DBT_WORKING_BRANCH, DBT_PROTECTED_BRANCHES
  Agent:    OPENAI_API_KEY, OPENAI_MODEL, DB_SCHEMA_PREFIX
  Analytics: SCHEMA_CONTEXT (comma-sep), QUERY_SCHEMA, FETCH_LIMIT
  Output:   OUTPUT_DIR (default: ./datagenteer_outputs)
  Cost:     PROMPT_COST_PER_1K, COMPLETION_COST_PER_1K
  Misc:     USER_REQUEST, RUN_DBT_COMPILE_FOR_ANALYTICS,
            RUN_DBT_BUILD_FOR_ANALYTICS
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv

load_dotenv()


def _to_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Settings:
    # ── Database ───────────────────────────────────────────────────────────────
    pg_user: str
    pg_password: str
    pg_host: str
    pg_port: str
    pg_dbname: str
    pg_uri: str

    # ── dbt project ────────────────────────────────────────────────────────────
    dbt_project_dir: Path
    models_dir: Path
    dbt_wrapper: str

    # ── Git safety (baseline agent) ────────────────────────────────────────────
    working_branch: str
    protected_branches: list[str]

    # ── LLM ────────────────────────────────────────────────────────────────────
    openai_model: str

    # ── Warehouse / analytics ──────────────────────────────────────────────────
    schema_prefix: str
    schema_context: list[str]
    query_schema: str
    fetch_limit: int

    # ── Output directories ─────────────────────────────────────────────────────
    output_dir: Path
    metrics_dir: Path
    logs_dir: Path
    cli_sessions_dir: Path
    backup_dir: Path

    # ── Cost estimation ────────────────────────────────────────────────────────
    prompt_cost_per_1k: float
    completion_cost_per_1k: float

    # ── Guardrails agent misc ──────────────────────────────────────────────────
    default_user_request: str
    run_dbt_compile_for_analytics: bool
    run_dbt_build_for_analytics: bool


def load_settings() -> Settings:
    # DB -----------------------------------------------------------------------
    pg_user = os.getenv("PG_USER", "postgres")
    pg_password = os.getenv("PG_PASSWORD", "")
    pg_host = os.getenv("PG_HOST", "localhost")
    pg_port = os.getenv("PG_PORT", "5432")
    pg_dbname = os.getenv("PG_DBNAME", "iLab")

    # Support legacy POSTGRES_URI / DB_URI direct overrides
    pg_uri = (
        os.getenv("PG_URI")
        or os.getenv("POSTGRES_URI")
        or os.getenv("DB_URI")
    )
    if not pg_uri:
        encoded_pw = quote_plus(pg_password) if pg_password else ""
        pg_uri = (
            f"postgresql+psycopg2://{pg_user}:{encoded_pw}"
            f"@{pg_host}:{pg_port}/{pg_dbname}"
        )

    # dbt ----------------------------------------------------------------------
    _repo_root = Path(__file__).resolve().parents[4]
    _default_dbt_dir = _repo_root / "retail_dbt_agentic"
    dbt_project_dir = Path(
        os.getenv("DBT_PROJECT_DIR")
        or os.getenv("DBT_PROJECT_PATH")
        or str(_default_dbt_dir)
    ).resolve()
    models_dir = dbt_project_dir / "models"

    # dbt wrapper: explicit path > shutil.which("dbt") > venv dbt
    dbt_wrapper = (
        os.getenv("DBT_WRAPPER")
        or os.getenv("DBT_WRAPPER_PATH")
        or shutil.which("dbt")
        or str(dbt_project_dir / "bin" / "dbt")
    )

    # Git safety ---------------------------------------------------------------
    working_branch = os.getenv("DBT_WORKING_BRANCH", "").strip()
    protected_raw = os.getenv("DBT_PROTECTED_BRANCHES", "main,master").strip()
    protected_branches = [b.strip() for b in protected_raw.split(",") if b.strip()]

    # LLM ----------------------------------------------------------------------
    openai_model = (
        os.getenv("OPENAI_MODEL")
        or os.getenv("OPENAI_MODEL_NAME")
        or "gpt-4o-mini"
    )

    # Warehouse ----------------------------------------------------------------
    schema_prefix = os.getenv("DB_SCHEMA_PREFIX", "agt_ws")
    query_schema = os.getenv("QUERY_SCHEMA", f"{schema_prefix}_n_gold")

    _default_schema_context = ",".join([
        f"{schema_prefix}_n_bronze",
        f"{schema_prefix}_n_silver",
        f"{schema_prefix}_n_gold",
        f"{schema_prefix}_d_bronze",
    ])
    schema_context = [
        s.strip()
        for s in os.getenv("SCHEMA_CONTEXT", _default_schema_context).split(",")
        if s.strip()
    ]

    fetch_limit = int(os.getenv("FETCH_LIMIT", "20"))

    # Output directories -------------------------------------------------------
    output_dir = Path(
        os.getenv("OUTPUT_DIR", str(_repo_root / "datagenteer_outputs"))
    ).resolve()
    metrics_dir = output_dir / "metrics"
    logs_dir = output_dir / "logs"
    cli_sessions_dir = logs_dir / "cli_sessions"
    backup_dir = output_dir / "backups" / "dbt"

    # Cost estimation ----------------------------------------------------------
    prompt_cost_per_1k = float(os.getenv("PROMPT_COST_PER_1K", "0.00015"))
    completion_cost_per_1k = float(os.getenv("COMPLETION_COST_PER_1K", "0.00060"))

    # Guardrails misc ----------------------------------------------------------
    default_user_request = os.getenv(
        "USER_REQUEST", "Show the top 10 products by total sales amount."
    )
    run_dbt_compile_for_analytics = _to_bool(
        os.getenv("RUN_DBT_COMPILE_FOR_ANALYTICS"), default=False
    )
    run_dbt_build_for_analytics = _to_bool(
        os.getenv("RUN_DBT_BUILD_FOR_ANALYTICS"), default=False
    )

    return Settings(
        pg_user=pg_user,
        pg_password=pg_password,
        pg_host=pg_host,
        pg_port=pg_port,
        pg_dbname=pg_dbname,
        pg_uri=pg_uri,
        dbt_project_dir=dbt_project_dir,
        models_dir=models_dir,
        dbt_wrapper=dbt_wrapper,
        working_branch=working_branch,
        protected_branches=protected_branches,
        openai_model=openai_model,
        schema_prefix=schema_prefix,
        schema_context=schema_context,
        query_schema=query_schema,
        fetch_limit=fetch_limit,
        output_dir=output_dir,
        metrics_dir=metrics_dir,
        logs_dir=logs_dir,
        cli_sessions_dir=cli_sessions_dir,
        backup_dir=backup_dir,
        prompt_cost_per_1k=prompt_cost_per_1k,
        completion_cost_per_1k=completion_cost_per_1k,
        default_user_request=default_user_request,
        run_dbt_compile_for_analytics=run_dbt_compile_for_analytics,
        run_dbt_build_for_analytics=run_dbt_build_for_analytics,
    )


settings = load_settings()
