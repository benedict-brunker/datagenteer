import re
import time

from metrics.guardrails_metrics import register_tool_call


def clean_sql(sql: str) -> str:
    sql = sql.strip()
    sql = re.sub(r"^```sql\s*", "", sql, flags=re.IGNORECASE)
    sql = re.sub(r"^```\s*", "", sql)
    sql = re.sub(r"\s*```$", "", sql)
    return sql.strip()


def validate_sql(sql: str, metrics: dict) -> tuple[bool, list[str]]:
    register_tool_call(metrics, "sql_validate")
    start = time.perf_counter()

    sql = clean_sql(sql)
    sql_upper = sql.upper()
    issues = []

    blocked_words = [
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "TRUNCATE",
        "ALTER",
        "CREATE",
        "GRANT",
        "REVOKE",
        "MERGE",
    ]

    if not (sql_upper.startswith("SELECT") or sql_upper.startswith("WITH")):
        issues.append("Query must start with SELECT or WITH.")

    for word in blocked_words:
        if re.search(rf"\b{word}\b", sql_upper):
            issues.append(f"Blocked keyword detected: {word}")

    if ";" in sql[:-1]:
        issues.append("Multiple statements detected.")

    is_valid = len(issues) == 0
    metrics["validation_time_sec"] = time.perf_counter() - start
    metrics["validation_passed"] = is_valid

    if is_valid:
        metrics["approvals"] += 1
    else:
        metrics["rejections"] += 1

    return is_valid, issues