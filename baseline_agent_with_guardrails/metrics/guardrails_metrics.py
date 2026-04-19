import json
from datetime import UTC, datetime

from config.settings import settings


def empty_metrics(user_request: str) -> dict:
    return {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "agent_type": settings.agent_type,
        "db_target": settings.db_target,
        "db_schema_prefix": settings.db_schema_prefix,
        "query_schema": settings.query_schema,
        "schema_context": settings.schema_context,
        "model": settings.model_name,
        "user_request": user_request,

        # Session metrics
        "total_session_duration_s": 0.0,
        "human_duration_s": 0.0,
        "agent_duration_s": 0.0,

        # Token + cost metrics
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "estimated_cost_usd": 0.0,

        # dbt metrics
        "dbt_compile_latency_s": 0.0,
        "dbt_build_latency_s": 0.0,
        "total_dbt_latency_s": 0.0,

        # Decision metrics
        "approvals": 0,
        "rejections": 0,

        # Tool metrics
        "total_tool_calls": 0,
        "tool_call_types": {},

        # Step timings
        "schema_load_time_sec": 0.0,
        "classification_time_sec": 0.0,
        "sql_generation_time_sec": 0.0,
        "validation_time_sec": 0.0,
        "query_time_sec": 0.0,

        # Outcome flags
        "sql_executed": False,
        "classification_safe_to_query": False,
        "validation_passed": False,
        "result_row_count": 0,
        "error": None,
    }


def register_tool_call(metrics: dict, tool_type: str) -> None:
    metrics["total_tool_calls"] += 1
    metrics["tool_call_types"][tool_type] = (
        metrics["tool_call_types"].get(tool_type, 0) + 1
    )


def recalc_cost(metrics: dict) -> None:
    prompt_cost = (
        metrics["prompt_tokens"] / 1000.0
    ) * settings.prompt_cost_per_1k

    completion_cost = (
        metrics["completion_tokens"] / 1000.0
    ) * settings.completion_cost_per_1k

    metrics["estimated_cost_usd"] = round(prompt_cost + completion_cost, 6)


def add_usage(metrics: dict, response) -> None:
    """
    Best-effort token collection from LangChain / OpenAI responses.
    """
    usage = getattr(response, "usage_metadata", None) or {}

    if not usage:
        response_meta = getattr(response, "response_metadata", None) or {}
        usage = (
            response_meta.get("token_usage", {})
            or response_meta.get("usage", {})
            or {}
        )

    metrics["prompt_tokens"] += int(
        usage.get("input_tokens", 0)
        or usage.get("prompt_tokens", 0)
        or 0
    )

    metrics["completion_tokens"] += int(
        usage.get("output_tokens", 0)
        or usage.get("completion_tokens", 0)
        or 0
    )

    metrics["total_tokens"] += int(usage.get("total_tokens", 0) or 0)

    recalc_cost(metrics)


def save_metrics(metrics: dict) -> None:
    with open(settings.metrics_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(metrics, default=str) + "\n")