from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus
import os

from config.load_env_vars import load_project_env


# Load .env first
ENV_PATH = load_project_env()


@dataclass(frozen=True)
class Settings:
    # Database
    pg_user: str
    pg_password: str
    pg_host: str
    pg_port: str
    pg_dbname: str
    pg_uri: str

    # Agent / model
    db_target: str
    model_name: str
    metrics_path: Path
    agent_type: str

    # dbt
    dbt_project_dir: Path
    dbt_wrapper: str
    db_schema_prefix: str
    query_schema: str
    default_user_request: str
    run_dbt_compile_for_analytics: bool
    run_dbt_build_for_analytics: bool
    fetch_limit: int

    # Warehouse context
    schema_context: list[str]

    # Cost settings
    prompt_cost_per_1k: float
    completion_cost_per_1k: float


def _to_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def load_settings() -> Settings:
    pg_user = os.getenv("PG_USER", "postgres")
    pg_password = os.getenv("PG_PASSWORD")
    pg_host = os.getenv("PG_HOST", "34.87.228.93")
    pg_port = os.getenv("PG_PORT", "5432")
    pg_dbname = os.getenv("PG_DBNAME", "retail-db-agentic")

    if not pg_password:
        raise ValueError("PG_PASSWORD is not set. Add it to your .env file.")

    pg_uri = (
        f"postgresql+psycopg2://{pg_user}:{quote_plus(pg_password)}"
        f"@{pg_host}:{pg_port}/{pg_dbname}"
    )

    db_target = os.getenv("DB_TARGET", "dev")
    model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    metrics_path = Path(os.getenv("METRICS_PATH", "agent_metrics.jsonl")).resolve()
    agent_type = "structured_single_agent_with_guardrails"

    dbt_project_dir = Path(
        os.getenv("DBT_PROJECT_DIR", ".")
    ).resolve()

    dbt_wrapper = os.getenv(
        "DBT_WRAPPER",
        str(dbt_project_dir / "bin" / "dbt")
    )

    db_schema_prefix = os.getenv("DB_SCHEMA_PREFIX", "agt_bro")
    query_schema = os.getenv("QUERY_SCHEMA", f"{db_schema_prefix}_n_gold")

    default_user_request = os.getenv(
        "USER_REQUEST",
        "Show the top 10 products by total sales amount."
    )

    run_dbt_compile_for_analytics = _to_bool(
        os.getenv("RUN_DBT_COMPILE_FOR_ANALYTICS"),
        default=False,
    )
    run_dbt_build_for_analytics = _to_bool(
        os.getenv("RUN_DBT_BUILD_FOR_ANALYTICS"),
        default=False,
    )

    fetch_limit = int(os.getenv("FETCH_LIMIT", "20"))

    schema_context_raw = os.getenv(
        "SCHEMA_CONTEXT",
        ",".join(
            [
                f"{db_schema_prefix}_n_bronze",
                f"{db_schema_prefix}_n_silver",
                f"{db_schema_prefix}_n_gold",
                f"{db_schema_prefix}_d_bronze",
            ]
        ),
    )

    schema_context = [
        s.strip()
        for s in schema_context_raw.split(",")
        if s.strip()
    ]

    prompt_cost_per_1k = float(os.getenv("PROMPT_COST_PER_1K", "0.00015"))
    completion_cost_per_1k = float(os.getenv("COMPLETION_COST_PER_1K", "0.00060"))

    return Settings(
        pg_user=pg_user,
        pg_password=pg_password,
        pg_host=pg_host,
        pg_port=pg_port,
        pg_dbname=pg_dbname,
        pg_uri=pg_uri,
        db_target=db_target,
        model_name=model_name,
        metrics_path=metrics_path,
        agent_type=agent_type,
        dbt_project_dir=dbt_project_dir,
        dbt_wrapper=dbt_wrapper,
        db_schema_prefix=db_schema_prefix,
        query_schema=query_schema,
        default_user_request=default_user_request,
        run_dbt_compile_for_analytics=run_dbt_compile_for_analytics,
        run_dbt_build_for_analytics=run_dbt_build_for_analytics,
        fetch_limit=fetch_limit,
        schema_context=schema_context,
        prompt_cost_per_1k=prompt_cost_per_1k,
        completion_cost_per_1k=completion_cost_per_1k,
    )


settings = load_settings()