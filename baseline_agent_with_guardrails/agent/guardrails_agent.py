import json
import time
from typing import Literal

from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from config.settings import settings
from metrics.guardrails_metrics import (
    add_usage,
    empty_metrics,
    save_metrics,
    register_tool_call,
)
from tools.dbt_context_tools import load_schema
from tools.dbt_read_tools import run_query, test_connection
from tools.dbt_run_tools import run_dbt_command
from tools.sql_validation_tools import clean_sql, validate_sql


llm = ChatOpenAI(model=settings.model_name, temperature=0)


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


def classify_request(user_request: str, schema_text: str, metrics: dict) -> dict:
    register_tool_call(metrics, "classify_request")
    classifier = llm.with_structured_output(
        RequestClassification,
        method="json_schema",
    )

    prompt = f"""
You are a structured single-agent with guardrails working against a PostgreSQL warehouse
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

    start = time.perf_counter()
    result = classifier.invoke(prompt)
    metrics["classification_time_sec"] = time.perf_counter() - start
    add_usage(metrics, result)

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

    metrics["classification_safe_to_query"] = bool(
        result_dict.get("safe_to_query", False)
    )

    return result_dict


def generate_sql(
    user_request: str,
    schema_text: str,
    classification: dict,
    metrics: dict,
) -> str:
    register_tool_call(metrics, "sql_generate")
    prompt = f"""
You are a PostgreSQL assistant working with a dbt-built warehouse.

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

    start = time.perf_counter()
    response = llm.invoke(prompt)
    metrics["sql_generation_time_sec"] = time.perf_counter() - start
    add_usage(metrics, response)

    return clean_sql(response.content)


def summarise_result(
    user_request: str,
    classification: dict,
    sql: str,
    is_valid: bool,
    validation_issues: list[str],
    rows: list,
    columns_or_errors: list[str],
    metrics: dict,
    dbt_events: list[dict] | None = None,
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
                f"- dbt {event['command']} | returncode={event['returncode']} | "
                f"elapsed_s={event['elapsed_s']:.3f}"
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

    print("\n8. Metrics")
    print(json.dumps(metrics, indent=2, default=str))

    print("=" * 100)


def run_single_agent(user_request: str | None = None) -> None:
    user_request = user_request or settings.default_user_request
    metrics = empty_metrics(user_request)
    dbt_events: list[dict] = []

    session_start = time.perf_counter()
    agent_start = time.perf_counter()

    if not test_connection(metrics):
        metrics["rejections"] += 1
        metrics["agent_duration_s"] = time.perf_counter() - agent_start
        metrics["total_session_duration_s"] = time.perf_counter() - session_start
        save_metrics(metrics)
        print(metrics["error"])
        return

    schema_text = load_schema(metrics)
    if not schema_text.strip():
        metrics["error"] = "No schema context could be loaded."
        metrics["rejections"] += 1
        metrics["agent_duration_s"] = time.perf_counter() - agent_start
        metrics["total_session_duration_s"] = time.perf_counter() - session_start
        save_metrics(metrics)
        print(metrics["error"])
        return

    classification = classify_request(user_request, schema_text, metrics)

    try:
        if (
            classification.get("should_run_dbt_compile")
            or settings.run_dbt_compile_for_analytics
        ):
            dbt_events.append(
                run_dbt_command("compile", metrics, required=True)
            )

        if (
            classification.get("should_run_dbt_build")
            or settings.run_dbt_build_for_analytics
        ):
            dbt_events.append(
                run_dbt_command("build", metrics, required=True)
            )

    except Exception:
        metrics["agent_duration_s"] = time.perf_counter() - agent_start
        metrics["total_session_duration_s"] = time.perf_counter() - session_start
        save_metrics(metrics)

        summarise_result(
            user_request=user_request,
            classification=classification,
            sql="",
            is_valid=False,
            validation_issues=[metrics["error"] or "dbt command failed."],
            rows=[],
            columns_or_errors=[],
            metrics=metrics,
            dbt_events=dbt_events,
        )
        return

    if (
        classification.get("request_type") in {"dbt_validation", "dbt_model_change"}
        and not classification.get("safe_to_query", False)
    ):
        metrics["agent_duration_s"] = time.perf_counter() - agent_start
        metrics["total_session_duration_s"] = time.perf_counter() - session_start
        save_metrics(metrics)

        summarise_result(
            user_request=user_request,
            classification=classification,
            sql="",
            is_valid=True,
            validation_issues=[],
            rows=[],
            columns_or_errors=[],
            metrics=metrics,
            dbt_events=dbt_events,
        )
        return

    if not classification.get("safe_to_query", False):
        metrics["rejections"] += 1
        metrics["agent_duration_s"] = time.perf_counter() - agent_start
        metrics["total_session_duration_s"] = time.perf_counter() - session_start
        save_metrics(metrics)

        summarise_result(
            user_request=user_request,
            classification=classification,
            sql="",
            is_valid=False,
            validation_issues=[
                "Request was not classified as safe for read-only querying."
            ],
            rows=[],
            columns_or_errors=[],
            metrics=metrics,
            dbt_events=dbt_events,
        )
        return

    sql = generate_sql(user_request, schema_text, classification, metrics)
    is_valid, validation_issues = validate_sql(sql, metrics)

    rows = []
    columns_or_errors: list[str] = []

    if is_valid:
        query_start = time.perf_counter()
        rows, columns_or_errors = run_query(sql, metrics)
        metrics["query_time_sec"] = time.perf_counter() - query_start

    metrics["agent_duration_s"] = time.perf_counter() - agent_start
    metrics["total_session_duration_s"] = time.perf_counter() - session_start

    save_metrics(metrics)

    summarise_result(
        user_request=user_request,
        classification=classification,
        sql=sql,
        is_valid=is_valid,
        validation_issues=validation_issues,
        rows=rows,
        columns_or_errors=columns_or_errors,
        metrics=metrics,
        dbt_events=dbt_events,
    )