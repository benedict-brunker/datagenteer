import os
from typing import List
from dotenv import load_dotenv
from langchain_community.utilities import SQLDatabase
from langchain_core.tools import tool

load_dotenv()

DB_URI = os.getenv("DB_URI", "postgresql+psycopg2://postgres:ilab@localhost:5433/iLab")
_db = SQLDatabase.from_uri(DB_URI)


@tool
def propose_sql_plan(sql_statements: List[str]) -> str:
    """Submit a complete, ordered batch of SQL statements for QA and human review.
    Each string in the list must be a single, complete, valid PostgreSQL statement.
    Table names MUST be schema-prefixed (e.g. normalized_star.dim_dates).
    This tool does NOT execute anything — it triggers the review pipeline."""
    import re
    valid_sql_starts = re.compile(
        r'^(alter|create|insert|update|delete|select|with|set|grant|revoke|comment|do|begin|commit|rollback)\b'
    )
    for stmt in sql_statements:
        stripped = stmt.strip().lower()

        # Block 1: CLI commands
        if re.match(r'^dbt\s', stripped) or stripped == "dbt":
            return (
                "CRITICAL ERROR: CLI commands are not allowed in propose_sql_plan. "
                "The Architect must use <DELEGATE>analyst</DELEGATE> for dbt tasks."
            )

        # Block 2: File path references (.yml, .yaml, models/)
        if re.search(r'\.(yml|yaml)\b', stripped) or re.search(r'\bmodels\s*/', stripped):
            return (
                "CRITICAL ERROR: SQL cannot operate on physical files. "
                "The Architect must use <FILE_CHANGES> to queue file modifications for the Developer."
            )

        # Block 3: Non-SQL statements
        if not valid_sql_starts.match(stripped):
            return (
                f"CRITICAL ERROR: Statement does not begin with a valid SQL keyword: '{stmt[:60]}'. "
                "propose_sql_plan only accepts valid PostgreSQL DDL/DML."
            )

    # The actual routing logic lives in graph.py; this stub is only here so the
    # Architect LLM can call it as a structured tool.
    return "SQL plan submitted for review."


@tool
def run_select_query(sql_query: str) -> str:
    """Execute a read-only SELECT query against PostgreSQL and return the results.

    This tool is for analytical queries only — it will reject any DDL/DML statements.
    The query MUST start with SELECT or WITH.
    Table names MUST be schema-prefixed (e.g. agt_ws_n_gold.g_dim_customers).

    Args:
        sql_query: A complete, valid PostgreSQL SELECT query.

    Returns:
        Query results as a formatted string, or an error message.
    """
    import re
    stripped = sql_query.strip().lower()
    if not re.match(r'^(select|with)\b', stripped):
        return "ERROR: Only SELECT/WITH queries are allowed. Use propose_sql_plan for DDL/DML."

    try:
        result = _db.run(sql_query)
        if not result:
            return "Query returned no results."
        return str(result)[:5000]  # Truncate very large results
    except Exception as exc:
        return f"Query execution failed: {exc}"


@tool
def execute_sql_batch(sql_statements: List[str]) -> str:
    """Execute a pre-approved ordered batch of SQL statements against PostgreSQL.
    Called only after human approval — never call this directly from an agent."""
    from sqlalchemy import create_engine, text

    engine = create_engine(DB_URI)
    results = []
    i = 0
    try:
        with engine.begin() as conn:  # auto-rollback on exception, auto-commit on success
            for i, stmt in enumerate(sql_statements, 1):
                conn.execute(text(stmt))
                results.append(f"[{i}] OK")
        summary = "Batch executed successfully:\n" + "\n".join(results)
        print(f"\033[92m[SQL_EXECUTOR] {summary}\033[0m")
        return summary
    except Exception as exc:
        msg = f"Execution failed at statement {i}: {exc} — ALL statements rolled back."
        print(f"\033[91m[SQL_EXECUTOR] {msg}\033[0m")
        return msg
    finally:
        engine.dispose()
