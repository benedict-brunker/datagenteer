"""Structured single-agent with guardrails.

Non-agentic pipeline: classify → (optional dbt) → generate SQL → validate → execute.
Metrics are recorded via BaselineSessionMetrics — identical output format to the
baseline agent so all three agents produce comparable experiment data.
"""
import json
import re
import subprocess
import time
from typing import Literal, Optional

from langchain_community.utilities import SQLDatabase
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text

from datagenteer.config.settings import settings
from datagenteer.metrics.baseline import (
    BaselineSessionMetrics,
    end_metrics_session,
    get_metrics_session,
    start_metrics_session,
)

llm = ChatOpenAI(model=settings.openai_model, temperature=0)

_engine = create_engine(settings.pg_uri)


# ── Pydantic schema for structured classification ─────────────────────────────


class RequestClassification(BaseModel):
    request_type: Literal[
        "analytics_query",
        "schema_inspection",
        "dbt_validation",
        "dbt_model_change",
        "other",
    ]
    business_goal: str
    preferred_layer: Literal["bronze", "silver", "gold", "unknown"] = "gold"
    relevant_schemas: list[str] = Field(default_factory=list)
    relevant_tables: list[str] = Field(default_factory=list)
    needs_join: bool = False
    safe_to_query: bool = False
    should_run_dbt_compile: bool = False
    should_run_dbt_build: bool = False


# ── Token extraction helper ───────────────────────────────────────────────────


def _extract_usage(response) -> tuple[int, int]:
    """Return (prompt_tokens, completion_tokens) from a LangChain response."""
    usage = getattr(response, "usage_metadata", None) or {}
    if not usage:
        meta = getattr(response, "response_metadata", None) or {}
        usage = meta.get("token_usage", {}) or meta.get("usage", {}) or {}
    prompt = int(
        usage.get("input_tokens", 0) or usage.get("prompt_tokens", 0) or 0
    )
    completion = int(
        usage.get("output_tokens", 0) or usage.get("completion_tokens", 0) or 0
    )
    return prompt, completion


# ── Infrastructure helpers ────────────────────────────────────────────────────


def _test_connection(session: BaselineSessionMetrics) -> bool:
    session.record_tool_execution("connection_test")
    try:
        with _engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        session.record_event("connection_error", error=str(exc))
        return False


def _load_schema(
    session: BaselineSessionMetrics,
    schemas: Optional[list[str]] = None,
) -> str:
    schemas = schemas or settings.schema_context
    t0 = time.perf_counter()
    blocks = []

    for schema_name in schemas:
        session.record_tool_execution("schema_load")
        try:
            schema_db = SQLDatabase.from_uri(settings.pg_uri, schema=schema_name)
            info = schema_db.get_table_info()
            blocks.append(
                f"=== SCHEMA {schema_name} ===\n{info}"
                if info.strip()
                else f"=== SCHEMA {schema_name} ===\n[No tables found]"
            )
        except Exception as exc:
            blocks.append(f"=== SCHEMA {schema_name} ===\n[Unavailable: {exc}]")

    session.record_event("schema_load_finished", duration_s=round(time.perf_counter() - t0, 3))
    return "\n\n".join(blocks)


def _run_dbt_command(
    subcommand: str,
    session: BaselineSessionMetrics,
    required: bool = True,
) -> dict:
    cmd_name = subcommand.split()[0].strip().lower()
    session.record_tool_execution(f"dbt_{cmd_name}")

    if cmd_name == "compile":
        session.start_dbt_compile()
    elif cmd_name == "build":
        session.start_dbt_build()

    result = subprocess.run(
        ["bash", "-lc", f"{settings.dbt_wrapper} {subcommand}"],
        cwd=str(settings.dbt_project_dir),
        capture_output=True,
        text=True,
    )

    success = result.returncode == 0

    if cmd_name == "compile":
        session.end_dbt_compile(success=success)
    elif cmd_name == "build":
        session.end_dbt_build(success=success)

    if success:
        session.record_approval()
    else:
        session.record_rejection()
        error_text = result.stderr.strip() or result.stdout.strip() or "Unknown dbt error."
        session.record_event("dbt_error", command=subcommand, error=error_text)
        if required:
            raise RuntimeError(f"dbt {subcommand} failed: {error_text}")

    return {
        "command": subcommand,
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }


def _clean_sql(sql: str) -> str:
    sql = sql.strip()
    sql = re.sub(r"^```sql\s*", "", sql, flags=re.IGNORECASE)
    sql = re.sub(r"^```\s*", "", sql)
    sql = re.sub(r"\s*```$", "", sql)
    return sql.strip()


def _validate_sql(
    sql: str, session: BaselineSessionMetrics
) -> tuple[bool, list[str]]:
    session.record_tool_execution("sql_validate")
    sql = _clean_sql(sql)
    sql_upper = sql.upper()
    issues = []

    blocked_words = [
        "INSERT", "UPDATE", "DELETE", "DROP", "TRUNCATE",
        "ALTER", "CREATE", "GRANT", "REVOKE", "MERGE",
    ]

    if not (sql_upper.startswith("SELECT") or sql_upper.startswith("WITH")):
        issues.append("Query must start with SELECT or WITH.")

    for word in blocked_words:
        if re.search(rf"\b{word}\b", sql_upper):
            issues.append(f"Blocked keyword detected: {word}")

    if ";" in sql[:-1]:
        issues.append("Multiple statements detected.")

    is_valid = len(issues) == 0
    if is_valid:
        session.record_approval()
    else:
        session.record_rejection()

    session.record_event("sql_validation", passed=is_valid, issues=issues)
    return is_valid, issues


def _run_query(
    sql: str, session: BaselineSessionMetrics
) -> tuple[list, list[str]]:
    session.record_tool_execution("sql_execute")
    try:
        with _engine.connect() as conn:
            result = conn.execute(text(sql))
            columns = list(result.keys())
            rows = result.fetchmany(settings.fetch_limit)
        session.record_event("query_result", row_count=len(rows))
        return rows, columns
    except Exception as exc:
        session.record_event("query_error", error=str(exc))
        return [], [f"Query failed: {exc}"]


# ── LLM pipeline steps ────────────────────────────────────────────────────────


def classify_request(
    user_request: str,
    schema_text: str,
    session: BaselineSessionMetrics,
) -> dict:
    session.record_tool_execution("classify_request")
    classifier = llm.with_structured_output(RequestClassification, method="json_schema")

    prompt = f"""You are a structured single-agent with guardrails working against a PostgreSQL warehouse
that is built with dbt.

Repository/workflow context:
- The warehouse is organized into normalized and denormalized branches.
- The dbt layers are bronze -> silver -> gold.
- Gold is usually the analytics-ready layer.
- Bronze and silver are mainly for staging, validation, cleaning, and lineage checks.
- The agent may also need to run dbt compile/build commands through a wrapper script.

Available schema context:
{schema_text}

Known schema names:
{settings.schema_context}

Default analytics schema:
{settings.query_schema}

User request:
{user_request}

Classify the request.

Rules:
- Use request_type = analytics_query for business-style SELECT questions.
- Use request_type = schema_inspection if the user mainly wants to inspect tables/columns/data layout.
- Use request_type = dbt_validation if the user wants compile/build/test style verification.
- Use request_type = dbt_model_change if the user is asking to modify dbt logic or sources.
- Mark safe_to_query = true only if the request can be answered with a read-only SQL query.
- Set should_run_dbt_compile/build when that would be appropriate.
- Prefer gold for business questions unless the request explicitly mentions bronze/silver.
- Only include relevant_schemas that appear in the known schema names list.
"""

    t0 = time.perf_counter()
    result = classifier.invoke(prompt)
    session.record_event("classification_finished", duration_s=round(time.perf_counter() - t0, 3))

    prompt_tok, completion_tok = _extract_usage(result)
    if prompt_tok or completion_tok:
        session.record_llm_usage(settings.openai_model, prompt_tok, completion_tok)

    result_dict = result.model_dump()

    result_dict["relevant_schemas"] = [
        s for s in result_dict.get("relevant_schemas", [])
        if s in settings.schema_context
    ]

    if (
        result_dict.get("request_type") == "analytics_query"
        and not result_dict.get("relevant_schemas")
    ):
        result_dict["relevant_schemas"] = [settings.query_schema]

    if (
        result_dict.get("request_type") == "analytics_query"
        and result_dict.get("preferred_layer") == "unknown"
    ):
        result_dict["preferred_layer"] = "gold"

    return result_dict


def generate_sql(
    user_request: str,
    schema_text: str,
    classification: dict,
    session: BaselineSessionMetrics,
) -> str:
    session.record_tool_execution("sql_generate")

    prompt = f"""You are a PostgreSQL assistant working with a dbt-built warehouse.

Project goal:
Evaluate a structured single-agent with guardrails for analytics-engineering style tasks.

SCHEMA CONTEXT:
{schema_text}

DEFAULT ANALYTICS SCHEMA:
{settings.query_schema}

USER REQUEST:
{user_request}

CLASSIFICATION:
{classification}

RULES:
- Use only tables and columns shown in the schema context above.
- Prefer analytics-ready tables from schema {settings.query_schema} for business questions.
- Only use bronze/silver tables if the request explicitly requires staging, cleaning, or validation detail.
- Always schema-qualify table names, for example: {settings.query_schema}.sales
- Do NOT qualify with database names.
- Write exactly one PostgreSQL read-only query.
- The query may start with SELECT or WITH.
- Do not use INSERT, UPDATE, DELETE, DROP, TRUNCATE, ALTER, CREATE, MERGE, GRANT, or REVOKE.
- Do not explain anything.
- Output SQL only.
"""

    t0 = time.perf_counter()
    response = llm.invoke(prompt)
    session.record_event("sql_generation_finished", duration_s=round(time.perf_counter() - t0, 3))

    prompt_tok, completion_tok = _extract_usage(response)
    if prompt_tok or completion_tok:
        session.record_llm_usage(settings.openai_model, prompt_tok, completion_tok)

    return _clean_sql(response.content)


# ── Output ────────────────────────────────────────────────────────────────────


def summarise_result(
    user_request: str,
    classification: dict,
    sql: str,
    is_valid: bool,
    validation_issues: list[str],
    rows: list,
    columns_or_errors: list[str],
    dbt_events: Optional[list[dict]] = None,
) -> None:
    dbt_events = dbt_events or []

    print("\n" + "=" * 100)
    print("STRUCTURED SINGLE-AGENT WITH GUARDRAILS (DBT-AWARE)")
    print("=" * 100)

    print("\n1. User request")
    print(user_request)

    print("\n2. Classification")
    print(json.dumps(classification, indent=2, default=str))

    print("\n3. dbt events")
    if dbt_events:
        for event in dbt_events:
            print(
                f"- dbt {event['command']} | returncode={event['returncode']}"
            )
    else:
        print("- No dbt commands were run.")

    print("\n4. Generated SQL")
    print(sql if sql else "[No SQL generated]")

    print("\n5. Validation")
    print(f"Safe: {is_valid}")
    if validation_issues:
        for issue in validation_issues:
            print(f"- {issue}")
    else:
        print("- No validation issues found.")

    print("\n6. Query result")
    if not sql:
        print("No SQL query was needed for this request.")
    elif not is_valid:
        print("Query was blocked before execution.")
    elif rows:
        print("Columns:", columns_or_errors)
        for row in rows:
            print(row)
    else:
        if (
            columns_or_errors
            and isinstance(columns_or_errors[0], str)
            and columns_or_errors[0].startswith("Query failed:")
        ):
            for err in columns_or_errors:
                print(err)
        else:
            print("No rows returned.")

    print("\n7. Final summary")
    if (
        classification.get("request_type") in {"dbt_validation", "dbt_model_change"}
        and not sql
    ):
        print("The request was handled as a dbt-aware workflow task.")
    elif not classification.get("safe_to_query", False):
        print("The request was classified as not suitable for safe read-only querying.")
    elif not is_valid:
        print("The SQL was blocked by guardrails.")
    elif rows:
        print("The request was completed successfully using a safe read-only query.")
    else:
        print("The SQL was valid, but no usable results were returned.")

    print("=" * 100)


# ── Main entry point ──────────────────────────────────────────────────────────


def run_single_agent(user_request: Optional[str] = None) -> None:
    user_request = user_request or settings.default_user_request
    session = start_metrics_session(session_label=user_request[:60])
    dbt_events: list[dict] = []

    if not _test_connection(session):
        end_metrics_session("error")
        print("Database connection failed.")
        return

    schema_text = _load_schema(session)
    if not schema_text.strip():
        session.record_event("error", reason="No schema context could be loaded.")
        end_metrics_session("error")
        print("No schema context could be loaded.")
        return

    classification = classify_request(user_request, schema_text, session)

    try:
        if (
            classification.get("should_run_dbt_compile")
            or settings.run_dbt_compile_for_analytics
        ):
            dbt_events.append(_run_dbt_command("compile", session, required=True))

        if (
            classification.get("should_run_dbt_build")
            or settings.run_dbt_build_for_analytics
        ):
            dbt_events.append(_run_dbt_command("build", session, required=True))

    except Exception:
        end_metrics_session("error")
        summarise_result(
            user_request=user_request,
            classification=classification,
            sql="",
            is_valid=False,
            validation_issues=["dbt command failed."],
            rows=[],
            columns_or_errors=[],
            dbt_events=dbt_events,
        )
        return

    if (
        classification.get("request_type") in {"dbt_validation", "dbt_model_change"}
        and not classification.get("safe_to_query", False)
    ):
        end_metrics_session("success")
        summarise_result(
            user_request=user_request,
            classification=classification,
            sql="",
            is_valid=True,
            validation_issues=[],
            rows=[],
            columns_or_errors=[],
            dbt_events=dbt_events,
        )
        return

    if not classification.get("safe_to_query", False):
        session.record_rejection()
        end_metrics_session("blocked")
        summarise_result(
            user_request=user_request,
            classification=classification,
            sql="",
            is_valid=False,
            validation_issues=["Request was not classified as safe for read-only querying."],
            rows=[],
            columns_or_errors=[],
            dbt_events=dbt_events,
        )
        return

    sql = generate_sql(user_request, schema_text, classification, session)
    is_valid, validation_issues = _validate_sql(sql, session)

    rows: list = []
    columns_or_errors: list[str] = []

    if is_valid:
        rows, columns_or_errors = _run_query(sql, session)

    session.mark_agent_response_finished()
    end_metrics_session("success" if is_valid and rows else "completed")

    summarise_result(
        user_request=user_request,
        classification=classification,
        sql=sql,
        is_valid=is_valid,
        validation_issues=validation_issues,
        rows=rows,
        columns_or_errors=columns_or_errors,
        dbt_events=dbt_events,
    )
