from sqlalchemy import create_engine, text

from config.settings import settings
from metrics.guardrails_metrics import register_tool_call


engine = create_engine(settings.pg_uri)


def test_connection(metrics: dict) -> bool:
    register_tool_call(metrics, "connection_test")

    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True

    except Exception as e:
        metrics["error"] = f"Database connection failed: {e}"
        return False


def run_query(sql: str, metrics: dict) -> tuple[list, list[str]]:
    register_tool_call(metrics, "sql_execute")

    try:
        with engine.connect() as conn:
            result = conn.execute(text(sql))
            columns = list(result.keys())
            rows = result.fetchmany(settings.fetch_limit)

        metrics["sql_executed"] = True
        metrics["result_row_count"] = len(rows)

        return rows, columns

    except Exception as e:
        metrics["error"] = f"Query failed: {e}"
        return [], [f"Query failed: {e}"]