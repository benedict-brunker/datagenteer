import time

from langchain_community.utilities import SQLDatabase

from config.settings import settings
from metrics.guardrails_metrics import register_tool_call


def load_schema(metrics: dict, schemas: list[str] | None = None) -> str:
    """
    Load schema context across multiple dbt-built schemas so the agent can reason
    across bronze / silver / gold and normalized / denormalized layers.
    """
    schemas = schemas or settings.schema_context
    start = time.perf_counter()
    blocks = []

    for schema_name in schemas:
        register_tool_call(metrics, "schema_load")

        try:
            schema_db = SQLDatabase.from_uri(settings.pg_uri, schema=schema_name)
            info = schema_db.get_table_info()

            if info.strip():
                blocks.append(f"=== SCHEMA {schema_name} ===\n{info}")
            else:
                blocks.append(f"=== SCHEMA {schema_name} ===\n[No tables found]")

        except Exception as e:
            blocks.append(f"=== SCHEMA {schema_name} ===\n[Unavailable: {e}]")

    metrics["schema_load_time_sec"] = time.perf_counter() - start
    return "\n\n".join(blocks)