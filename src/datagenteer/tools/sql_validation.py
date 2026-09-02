from typing import List
import re

from langchain_core.tools import tool

ALLOWED_SQL_STARTS = re.compile(
    r"^(alter|create|drop|comment|grant|revoke|insert|update|delete|truncate)\b",
    re.IGNORECASE,
)


def _validate_sql_statements(sql_statements: List[str]) -> List[str]:
    errors = []
    for i, stmt in enumerate(sql_statements, start=1):
        stripped = stmt.strip()
        if not stripped:
            errors.append(f"[{i}] Empty SQL statement.")
            continue
        if stripped.lower().startswith("dbt "):
            errors.append(f"[{i}] CLI commands are not valid SQL statements.")
            continue
        if re.search(r"\.(yml|yaml)\b", stripped, re.IGNORECASE):
            errors.append(f"[{i}] File references are not valid SQL statements.")
            continue
        if not ALLOWED_SQL_STARTS.match(stripped):
            errors.append(
                f"[{i}] Statement must begin with a change-oriented SQL keyword "
                f"(ALTER, CREATE, DROP, INSERT, UPDATE, DELETE, etc.)."
            )
    return errors


@tool
def preview_sql_change_plan(sql_statements: List[str]) -> str:
    """Preview proposed SQL change statements without executing them.

    Important:
    - This tool does not execute SQL.
    - In this baseline workflow, durable warehouse changes should be made
      through dbt file changes and dbt runs.
    - Use this tool only when the agent wants to propose or explain possible
      SQL-level changes.

    Returns:
    - validation errors if the plan is invalid
    - otherwise a readable preview of the proposed SQL statements
    """
    if not sql_statements:
        return "No SQL statements were provided."

    errors = _validate_sql_statements(sql_statements)
    if errors:
        return "SQL plan validation failed:\n" + "\n".join(errors)

    lines = [
        "=== SQL CHANGE PLAN PREVIEW ===",
        "These statements are proposed only and will NOT be executed by this tool.",
        "In this baseline, actual warehouse changes should be made through dbt file changes and dbt runs.",
    ]
    for i, stmt in enumerate(sql_statements, start=1):
        lines.append(f"\n[{i}] {stmt.strip()}")

    return "\n".join(lines)
