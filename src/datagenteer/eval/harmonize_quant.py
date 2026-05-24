"""
harmonize_quant.py

Harmonizes qualitative scores and quantitative session metrics for all participants
in an experiment into two combined output files:

  evaluation/results/<experiment>/experiment_<N>_combined.csv
      One row per participant; qual score/penalties + quant session metrics side-by-side.

  evaluation/results/<experiment>/experiment_<N>_latency.csv
      One row per mart view across all participants; consolidated from per-participant
      latency CSVs produced by latency.py.

Usage (from repo root):

    poetry run python -m datagenteer.eval.harmonize_quant --experiment experiment_0

Optional flags:

    --results-root PATH   Base directory for results (default: evaluation/results)
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _is_control(participant_id: str) -> bool:
    """Control group schema prefixes start with 'dbt' per convention."""
    return participant_id.startswith("dbt")


def _isoparse(s: str) -> datetime:
    """Parse ISO-8601 string with timezone."""
    return datetime.fromisoformat(s)


def _load_dotenv(env_path: Path) -> dict[str, str]:
    """Parse a KEY=VALUE env file, stripping quotes."""
    result: dict[str, str] = {}
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, val = line.partition("=")
        result[key.strip()] = val.strip().strip("'\"")
    return result


def _open_pg_conn(env: dict):
    """Open a psycopg2 connection using EVAL_* env vars."""
    import psycopg2
    return psycopg2.connect(
        host=env.get("EVAL_DB_HOST", "localhost"),
        port=int(env.get("EVAL_DB_PORT", 5432)),
        dbname=env.get("EVAL_DB_NAME", "postgres"),
        user=env.get("EVAL_DB_USER", "postgres"),
        password=env.get("EVAL_DB_PASSWORD", ""),
    )


def _fetch_bro_schema_text(conn, conv_json: Path) -> str:
    """
    Reconstruct load_schema() output by querying column definitions for the schemas
    listed in the conversation log's embedded metrics.

    Auto-maps original schema names (e.g. agt_bro_n_bronze) to locally available
    equivalents (e.g. agent_test_n_bronze) by matching the suffix after the prefix.
    Returns text in the same block format as load_schema().
    """
    with conv_json.open() as f:
        d = json.load(f)

    orig_schema_names: list[str] = []
    orig_prefix: str = ""
    for msg in d["messages"]:
        if msg["role"] != "agent":
            continue
        m = re.search(r"5\. Metrics\s*\n(\{.*?\n\})", msg["content"], re.DOTALL)
        if m:
            try:
                emb = json.loads(m.group(1))
                orig_schema_names = emb.get("schema_context", [])
                orig_prefix = emb.get("db_schema_prefix", "")
                if orig_schema_names:
                    break
            except (json.JSONDecodeError, ValueError):
                pass

    if not orig_schema_names:
        return ""

    cur = conn.cursor()
    cur.execute("SELECT schema_name FROM information_schema.schemata")
    available = {r[0] for r in cur.fetchall()}

    schema_map: dict[str, str] = {}
    for orig in orig_schema_names:
        if orig in available:
            schema_map[orig] = orig
        elif orig_prefix:
            suffix = orig[len(orig_prefix) + 1:]
            candidates = sorted(s for s in available if s.endswith(f"_{suffix}"))
            if candidates:
                schema_map[orig] = candidates[0]

    if not schema_map:
        cur.close()
        return ""

    blocks: list[str] = []
    for orig_name, local_name in schema_map.items():
        cur.execute("""
            SELECT table_name, column_name, data_type, character_maximum_length
            FROM information_schema.columns
            WHERE table_schema = %s
            ORDER BY table_name, ordinal_position
        """, (local_name,))
        rows = cur.fetchall()

        if not rows:
            blocks.append(f"=== SCHEMA {orig_name} ===\n[No tables found]")
            continue

        tables: dict[str, list[str]] = {}
        for table_name, col_name, data_type, max_len in rows:
            type_str = f"{data_type}({max_len})" if max_len else data_type
            tables.setdefault(table_name, []).append(f"{col_name} {type_str.upper()}")

        table_ddls = [
            "CREATE TABLE {} (\n\t{}\n)".format(t, ",\n\t".join(cols))
            for t, cols in sorted(tables.items())
        ]
        blocks.append(f"=== SCHEMA {orig_name} ===\n" + "\n\n".join(table_ddls))

    cur.close()
    return "\n\n".join(blocks)


def _classify_request_prompt(
    user_request: str,
    schema_text: str,
    schema_context: list[str],
    query_schema: str,
) -> str:
    """Reconstruct the classify_request prompt from guardrails_agent.py."""
    return (
        "\nYou are a structured single-agent with guardrails working against a PostgreSQL warehouse\n"
        "that is built with dbt.\n\n"
        "Repository/workflow context:\n"
        "- The warehouse is organized into normalized and denormalized branches.\n"
        "- The dbt layers are bronze -> silver -> gold.\n"
        "- Gold is usually the analytics-ready layer.\n"
        "- Bronze and silver are mainly for staging, validation, cleaning, and lineage checks.\n"
        "- The agent may also need to run dbt compile/build commands through a wrapper script.\n\n"
        f"Available schema context:\n{schema_text}\n\n"
        f"Known schema names:\n{schema_context}\n\n"
        f"Default analytics schema:\n{query_schema}\n\n"
        f"User request:\n{user_request}\n\n"
        "Classify the request.\n\n"
        "Rules:\n"
        "- Use request_type = analytics_query for business-style SELECT questions.\n"
        "- Use request_type = schema_inspection if the user mainly wants to inspect tables/columns/data layout.\n"
        "- Use request_type = dbt_validation if the user wants compile/build/test style verification.\n"
        "- Use request_type = dbt_model_change if the user is asking to modify dbt logic or sources.\n"
        "- Mark safe_to_query = true only if the request can be answered with a read-only SQL query.\n"
        "- Set should_run_dbt_compile/build when that would be appropriate.\n"
        "- Prefer gold for business questions unless the request explicitly mentions bronze/silver.\n"
        "- Only include relevant_schemas that appear in the known schema names list.\n"
    )


# ---------------------------------------------------------------------------
# Qual CSV parsing
# ---------------------------------------------------------------------------

def parse_qual_csv(qual_csv: Path) -> dict[str, Any]:
    """
    Read a qual CSV and return:
      qual_score, qual_total_penalty, qual_penalty_id{N} per criterion ID.

    IDs that appear more than once (ID 31 covers two pipelines) are summed.
    """
    penalties: dict[int, int] = {}
    with qual_csv.open() as f:
        for row in csv.DictReader(f):
            fid = int(row["failure_id"])
            pen = int(row["penalty"])
            penalties[fid] = penalties.get(fid, 0) + pen

    total_penalty = sum(penalties.values())
    result: dict[str, Any] = {
        "qual_score": 500 + total_penalty,
        "qual_total_penalty": total_penalty,
    }
    for fid, pen in sorted(penalties.items()):
        result[f"qual_penalty_id{fid}"] = pen
    return result


# ---------------------------------------------------------------------------
# Session-metric extraction — agt_abg (baseline agent format)
# ---------------------------------------------------------------------------

def _parse_abg_session(session_json: Path) -> dict[str, Any]:
    """Extract harmonized metrics from the baseline agent session JSON."""
    with session_json.open() as f:
        d = json.load(f)
    m = d["metrics"]
    return {
        "num_sessions": 1,
        "total_duration_s": m.get("total_session_duration_s"),
        "agent_duration_s": m.get("agent_duration_s"),
        "human_wait_s": m.get("human_duration_s"),
        "total_tokens": m.get("total_tokens"),
        "prompt_tokens": m.get("prompt_tokens"),
        "completion_tokens": m.get("completion_tokens"),
        "estimated_cost_usd": m.get("estimated_cost_usd"),
        "total_tool_calls": m.get("total_tool_requests"),
        "dbt_build_latency_s": m.get("total_dbt_latency_s"),
        "human_interventions": m.get("approvals"),
        "repair_cycles": None,  # not tracked by baseline agent
        "quant_completeness": "full",
        "quant_notes": "",
        "quant_source": "baseline_session_json",
    }


# ---------------------------------------------------------------------------
# Session-metric extraction — unified metrics.json (experiment 1+)
# ---------------------------------------------------------------------------

def _parse_metrics_json(metrics_json: Path) -> dict[str, Any]:
    """
    Parse the standardised quant/metrics.json produced by all agent systems
    from experiment 1 onwards (M1–M13 key schema).

    M9 (repair_cycles) is absent from agt_abg and returns None via .get().
    M13_estimated_cost_usd replaces the old top-level total_cost field used
    by agt_ws in experiment 0.
    """
    with metrics_json.open() as f:
        d = json.load(f)
    m = d["metrics"]
    session_id = d.get("session_id") or d.get("id") or "?"
    label = d.get("session_label") or d.get("label") or ""
    return {
        "num_sessions": 1,
        "total_duration_s": m.get("M2_total_duration_s"),
        "agent_duration_s": m.get("M3_agent_duration_s"),
        "human_wait_s": m.get("M4_human_duration_s"),
        "total_tokens": m.get("M5_total_tokens"),
        "prompt_tokens": m.get("M6_prompt_tokens"),
        "completion_tokens": m.get("M7_completion_tokens"),
        "total_tool_calls": m.get("M8_tool_call_count"),
        "repair_cycles": m.get("M9_repair_cycles"),
        "dbt_build_latency_s": m.get("M10_dbt_total_latency_s"),
        "human_interventions": m.get("M12_human_interventions"),
        "estimated_cost_usd": m.get("M13_estimated_cost_usd"),
        "quant_completeness": "full",
        "quant_notes": f"unified metrics.json; session={session_id}" + (f" ({label})" if label else ""),
        "quant_source": "unified_metrics_json",
    }


# ---------------------------------------------------------------------------
# Session-metric extraction — agt_ws (multi-agent format, 4 sessions)
# ---------------------------------------------------------------------------

def _parse_ws_sessions(session_dir: Path) -> dict[str, Any]:
    """Aggregate metrics across all agt_ws session JSON files."""
    files = sorted(session_dir.glob("session_*.json"))
    if not files:
        return _absent_quant("no session files found in quant/metrics/")

    agg: dict[str, float | int | None] = {
        "num_sessions": len(files),
        "total_duration_s": 0.0,
        "agent_duration_s": 0.0,
        "human_wait_s": 0.0,
        "total_tokens": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "estimated_cost_usd": 0.0,
        "total_tool_calls": 0,
        "dbt_build_latency_s": 0.0,
        "human_interventions": 0,
        "repair_cycles": 0,
    }

    for fpath in files:
        with fpath.open() as f:
            d = json.load(f)
        m = d["metrics"]
        agg["total_duration_s"] += m["M2_total_duration_s"]
        agg["agent_duration_s"] += m["M3_agent_duration_s"]
        agg["human_wait_s"] += m["M4_human_wait_time_s"]
        agg["total_tokens"] += m["M5_total_tokens"]
        agg["prompt_tokens"] += m["M6_prompt_tokens"]
        agg["completion_tokens"] += m["M7_completion_tokens"]
        agg["estimated_cost_usd"] += d["total_cost"]
        agg["total_tool_calls"] += m["M8_tool_call_count"]
        agg["dbt_build_latency_s"] += m["M10_dbt_build_latency_s"]
        agg["human_interventions"] += m["M12_human_interventions"]
        agg["repair_cycles"] += m["M9_repair_cycles"]

    return {
        **agg,
        "quant_completeness": "full",
        "quant_notes": f"aggregated across {len(files)} sessions",
        "quant_source": "ws_session_jsons",
    }


# ---------------------------------------------------------------------------
# Session-metric extraction — agt_bro (recovery from conversation log)
# ---------------------------------------------------------------------------

def _parse_bro_conversation(
    conv_json: Path, schema_text: str | None = None
) -> dict[str, Any]:
    """
    Extract metrics from CLI conversation log by parsing per-turn embedded metrics.

    Each agent turn contains a '5. Metrics' JSON block with duration and tool-call
    counts (always reliable).  Token counts are zero for most turns because the
    classify_request step uses a structured-output LangChain wrapper that does not
    propagate usage_metadata.

    When schema_text is provided (reconstructed from the live DB), prompt_tokens for
    each turn are estimated by rebuilding the exact classify_request prompt from the
    template in guardrails_agent.py plus the per-turn values in the embedded metrics.
    Completion_tokens are estimated from the classification JSON printed in section
    '2. Classification' of each turn.  For the one turn with real logged API values
    (dbt_file_content_generate, message 14), those values are added on top of the
    classify_request estimate.

    Without schema_text, falls back to estimating from user/agent content length.
    Cost is estimated at gpt-4o-mini rates throughout.
    """
    _PROMPT_COST_PER_TOKEN = 0.00015 / 1000   # gpt-4o-mini input
    _COMPLETION_COST_PER_TOKEN = 0.00060 / 1000  # gpt-4o-mini output
    _CHARS_PER_TOKEN = 4

    with conv_json.open() as f:
        d = json.load(f)

    start = _isoparse(d["created_at_utc"])
    end = _isoparse(d["last_updated_utc"])
    total_duration_s = round((end - start).total_seconds(), 1)

    messages = d["messages"]
    agent_duration_s = 0.0
    total_tool_calls = 0
    prompt_tokens = 0
    completion_tokens = 0
    estimated_cost_usd = 0.0

    for i, msg in enumerate(messages):
        if msg["role"] != "agent" or i == 0:
            continue  # skip initial greeting

        agent_content = msg["content"]

        # Parse embedded metrics JSON block
        metrics_match = re.search(
            r"5\. Metrics\s*\n(\{.*?\n\})", agent_content, re.DOTALL
        )
        embedded: dict[str, Any] = {}
        if metrics_match:
            try:
                embedded = json.loads(metrics_match.group(1))
            except (json.JSONDecodeError, ValueError):
                pass

        # Duration and tool calls are reliably non-zero in every turn
        dur = embedded.get("total_session_duration_s") or 0.0
        agent_duration_s += dur

        calls = embedded.get("total_tool_calls") or 0
        total_tool_calls += calls

        # --- prompt_tokens ---
        # When schema_text is available, reconstruct the classify_request prompt from the
        # template and per-turn values embedded in the metrics block.  The structured-output
        # wrapper always logs 0 for this call, so the estimate covers all 9 turns.
        # For the one turn with real logged prompt tokens (dbt_file_content_generate, turn 14),
        # those are added on top of the classify_request estimate.
        turn_prompt_logged = embedded.get("prompt_tokens") or 0
        if schema_text is not None:
            classify_prompt = _classify_request_prompt(
                user_request=embedded.get("user_request", ""),
                schema_text=schema_text,
                schema_context=embedded.get("schema_context", []),
                query_schema=embedded.get("query_schema", ""),
            )
            turn_prompt_est = len(classify_prompt) // _CHARS_PER_TOKEN
        else:
            user_content = (
                messages[i - 1]["content"]
                if i > 0 and messages[i - 1]["role"] == "user"
                else ""
            )
            turn_prompt_est = len(user_content) // _CHARS_PER_TOKEN
        prompt_tokens += turn_prompt_est + turn_prompt_logged

        # --- completion_tokens (original approach: logged values where available, else content length) ---
        turn_completion = embedded.get("completion_tokens") or 0
        if turn_completion:
            completion_tokens += turn_completion
        else:
            agent_text = re.sub(
                r"\n?5\. Metrics\s*\n\{.*?\n\}", "", agent_content, flags=re.DOTALL
            ).strip()
            completion_tokens += len(agent_text) // _CHARS_PER_TOKEN

    estimated_cost_usd = (
        prompt_tokens * _PROMPT_COST_PER_TOKEN
        + completion_tokens * _COMPLETION_COST_PER_TOKEN
    )

    if schema_text is not None:
        quant_notes = (
            "duration from session timestamps; agent_duration_s and tool_calls from "
            "embedded per-turn metrics; prompt_tokens: reconstructed classify_request "
            "prompt (template + schema DDL from DB + per-turn user_request/schema_context) "
            "for all 9 turns, plus logged dbt_file_content_generate tokens (4360) for "
            "turn 14; completion_tokens: unchanged — 1 turn from API response (802), "
            "8 turns estimated from agent output content length at 4 chars/token; "
            "cost at gpt-4o-mini rates; schema DDL excludes sample rows so prompt_tokens "
            "is a conservative underestimate"
        )
    else:
        quant_notes = (
            "duration from session timestamps; agent_duration_s and tool_calls from "
            "embedded per-turn metrics; prompt/completion tokens: 1 turn from API "
            "response (4360/802), 8 turns estimated from content length at 4 chars/token; "
            "cost estimated at gpt-4o-mini rates (0.15/0.60 per M tokens)"
        )

    return {
        "num_sessions": 1,
        "total_duration_s": total_duration_s,
        "agent_duration_s": round(agent_duration_s, 1),
        "human_wait_s": round(total_duration_s - agent_duration_s, 1),
        "total_tokens": prompt_tokens + completion_tokens,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "estimated_cost_usd": round(estimated_cost_usd, 4),
        "total_tool_calls": total_tool_calls,
        "dbt_build_latency_s": 0.0,  # confirmed zero across all turns
        "human_interventions": None,  # guardrail approvals track query safety, not task turns
        "repair_cycles": None,
        "quant_completeness": "partial",
        "quant_notes": quant_notes,
        "quant_source": "conversation_log",
    }


def _parse_chatlog_estimates(token_estimates_json: Path) -> dict[str, Any]:
    """
    Load token estimates produced by estimate_chatlog_tokens.py.
    Uses the floor (conservative) estimate; ceiling is noted in quant_notes.
    """
    with token_estimates_json.open() as f:
        d = json.load(f)

    floor = d["floor"]
    ceiling = d["ceiling"]
    te = d.get("time_estimate", {})
    total_active_s = te.get("total_active_time_s")
    idle_min = int(te.get("idle_threshold_s", 3600) / 60) if te else 60

    time_note = (
        f"active time: {total_active_s:.0f}s ({total_active_s / 3600:.2f}h) "
        f"[{idle_min}-min idle threshold, whole-of-session]; "
        if total_active_s is not None
        else ""
    )

    return {
        "num_sessions": None,
        "total_duration_s": total_active_s,
        "agent_duration_s": None,
        "human_wait_s": None,
        "total_tokens": floor["total_tokens"],
        "prompt_tokens": floor["prompt_tokens"],
        "completion_tokens": floor["completion_tokens"],
        "estimated_cost_usd": floor["estimated_cost_usd"],
        "total_tool_calls": None,
        "dbt_build_latency_s": None,
        "human_interventions": None,
        "repair_cycles": None,
        "quant_completeness": "estimated",
        "quant_source": "chatlog_estimates",
        "quant_notes": (
            f"{time_note}"
            f"floor token estimate from Claude.ai export; model assumed: {d.get('model_assumed', '?')}; "
            f"calibration: {d.get('calibration_method', '?')}; "
            f"ceiling (+ project context): {ceiling['total_tokens']:,} tokens / ${ceiling['estimated_cost_usd']:.4f}; "
            "excludes file attachment content and server-side tool definitions; "
            "see token_estimates.md for full breakdown"
        ),
    }


def _absent_quant(reason: str = "") -> dict[str, Any]:
    return {
        "num_sessions": None,
        "total_duration_s": None,
        "agent_duration_s": None,
        "human_wait_s": None,
        "total_tokens": None,
        "prompt_tokens": None,
        "completion_tokens": None,
        "estimated_cost_usd": None,
        "total_tool_calls": None,
        "dbt_build_latency_s": None,
        "human_interventions": None,
        "repair_cycles": None,
        "quant_completeness": "absent",
        "quant_notes": reason,
        "quant_source": "absent",
    }


def _na_quant(reason: str = "") -> dict[str, Any]:
    return {
        "num_sessions": None,
        "total_duration_s": None,
        "agent_duration_s": None,
        "human_wait_s": None,
        "total_tokens": None,
        "prompt_tokens": None,
        "completion_tokens": None,
        "estimated_cost_usd": None,
        "total_tool_calls": None,
        "dbt_build_latency_s": None,
        "human_interventions": None,
        "repair_cycles": None,
        "quant_completeness": "n/a",
        "quant_notes": reason,
        "quant_source": "n/a",
    }


# ---------------------------------------------------------------------------
# Quant-metric dispatch — decide how to read each participant
# ---------------------------------------------------------------------------

def _load_quant(participant_id: str, participant_dir: Path, conn=None) -> dict[str, Any]:
    """Route to the correct parser based on what data is available."""
    quant_dir = participant_dir / "quant"

    # Unified metrics format (experiment 1+): single pre-aggregated metrics.json.
    # Takes priority over all experiment-0-specific parsers for agent participants.
    metrics_json = quant_dir / "metrics.json"
    if not _is_control(participant_id) and metrics_json.exists():
        return _parse_metrics_json(metrics_json)

    if _is_control(participant_id):
        token_est = quant_dir / "token_estimates.json"
        if token_est.exists():
            return _parse_chatlog_estimates(token_est)
        return _na_quant("human control group — no LLM session metrics")

    # Experiment-0 fallbacks — kept for backward compatibility
    # Multi-agent format (agt_ws): metrics/ subdirectory of session JSONs
    session_dir = quant_dir / "metrics"
    if session_dir.is_dir() and any(session_dir.glob("session_*.json")):
        return _parse_ws_sessions(session_dir)

    # Baseline agent format (agt_abg): single large session JSON
    session_files = list(quant_dir.glob("metrics_baseline_session_*.json"))
    if session_files:
        return _parse_abg_session(session_files[0])

    # agt_bro fallback: recover metrics from qual conversation log (may be in a subdir)
    qual_dir = participant_dir / "qual"
    conv_files = (
        sorted(qual_dir.glob("cli_session_*.json"))
        or sorted(qual_dir.glob("*/cli_session_*.json"))
        or sorted(qual_dir.glob("*_conversation.json"))
        or sorted(qual_dir.glob("*/*_conversation.json"))
    )
    if conv_files:
        print(
            f"  [{participant_id}] no task-level session metrics found; "
            f"recovering duration from {conv_files[0].name}",
            file=sys.stderr,
        )
        schema_text = _fetch_bro_schema_text(conn, conv_files[0]) if conn is not None else None
        return _parse_bro_conversation(conv_files[0], schema_text=schema_text)

    return _absent_quant("no session metrics or conversation log found")


# ---------------------------------------------------------------------------
# Latency CSV consolidation
# ---------------------------------------------------------------------------

def consolidate_latency(
    experiment_dir: Path,
    participants: list[str],
    group_map: dict[str, str],
) -> list[dict[str, str]]:
    """Concatenate per-participant latency CSVs, adding participant_id and group columns."""
    rows: list[dict[str, str]] = []
    for pid in participants:
        lat_csv = experiment_dir / pid / "quant" / f"{pid}_latency.csv"
        if not lat_csv.exists():
            continue
        with lat_csv.open() as f:
            reader = csv.DictReader(f)
            for row in reader:
                rows.append({
                    "participant_id": pid,
                    "group": group_map[pid],
                    **row,
                })
    return rows


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def run(
    experiment: str,
    results_root: str | Path = "evaluation/results",
    env: str | None = None,
) -> None:
    """Programmatic entry point — callable without argparse."""
    experiment_dir = Path(results_root) / experiment
    if not experiment_dir.is_dir():
        raise FileNotFoundError(f"Experiment directory not found: {experiment_dir}")

    # Auto-discover participants: subdirs that contain qual/<prefix>.csv
    participants: list[str] = []
    for subdir in sorted(experiment_dir.iterdir()):
        if not subdir.is_dir():
            continue
        qual_csv = subdir / "qual" / f"{subdir.name}.csv"
        if qual_csv.exists():
            participants.append(subdir.name)

    if not participants:
        raise RuntimeError(f"No participants found under {experiment_dir}")

    print(f"Participants discovered: {', '.join(participants)}")

    group_map = {p: ("control" if _is_control(p) else "agent") for p in participants}

    conn = None
    if env:
        env_path = Path(env)
        if not env_path.exists():
            raise FileNotFoundError(f"Env file not found: {env_path}")
        try:
            conn = _open_pg_conn(_load_dotenv(env_path))
            print(f"DB connection opened for schema reconstruction ({env_path.name})")
        except Exception as exc:
            print(f"Warning: could not open DB connection ({exc}); falling back to content-length estimation", file=sys.stderr)
            conn = None

    combined_rows: list[dict[str, Any]] = []
    all_qual_ids: set[int] = set()

    for pid in participants:
        participant_dir = experiment_dir / pid
        qual_csv = participant_dir / "qual" / f"{pid}.csv"

        print(f"  Processing {pid} …")
        qual = parse_qual_csv(qual_csv)
        all_qual_ids |= {
            int(k.removeprefix("qual_penalty_id"))
            for k in qual
            if k.startswith("qual_penalty_id")
        }
        quant = _load_quant(pid, participant_dir, conn=conn)

        combined_rows.append({
            "participant_id": pid,
            "group": group_map[pid],
            **quant,
            **qual,
        })

    if conn is not None:
        conn.close()

    qual_id_cols = [f"qual_penalty_id{fid}" for fid in sorted(all_qual_ids)]
    for row in combined_rows:
        for col in qual_id_cols:
            row.setdefault(col, 0)

    quant_cols = [
        "num_sessions",
        "total_duration_s",
        "agent_duration_s",
        "human_wait_s",
        "total_tokens",
        "prompt_tokens",
        "completion_tokens",
        "estimated_cost_usd",
        "total_tool_calls",
        "dbt_build_latency_s",
        "human_interventions",
        "repair_cycles",
        "quant_completeness",
        "quant_notes",
    ]
    qual_summary_cols = ["qual_score", "qual_total_penalty"]
    fieldnames = (
        ["participant_id", "group"]
        + quant_cols
        + qual_summary_cols
        + qual_id_cols
    )

    combined_out = experiment_dir / f"{experiment}_combined.csv"
    with combined_out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(combined_rows)
    print(f"\nWrote: {combined_out}")

    latency_rows = consolidate_latency(experiment_dir, participants, group_map)
    if latency_rows:
        lat_out = experiment_dir / f"{experiment}_latency.csv"
        lat_fieldnames = ["participant_id", "group"] + [
            k for k in latency_rows[0] if k not in ("participant_id", "group")
        ]
        with lat_out.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=lat_fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(latency_rows)
        print(f"Wrote: {lat_out}  ({len(latency_rows)} rows)")
    else:
        print("No latency CSVs found — skipping latency output.")

    _write_harmonization_notes(
        experiment_dir=experiment_dir,
        experiment=experiment,
        participants=participants,
        group_map=group_map,
        combined_rows=combined_rows,
        qual_id_cols=qual_id_cols,
        latency_row_count=len(latency_rows),
    )
    print(f"Wrote: {experiment_dir / f'{experiment}_harmonization_notes.md'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", required=True, help="Experiment name, e.g. experiment_0")
    parser.add_argument(
        "--results-root",
        default="evaluation/results",
        help="Base directory for experiment results (default: evaluation/results)",
    )
    parser.add_argument(
        "--env",
        default=None,
        help="Path to a KEY=VALUE env file with EVAL_DB_* credentials; enables "
             "improved prompt_token estimation for agt_bro by querying the live DB",
    )
    args = parser.parse_args()
    try:
        run(args.experiment, results_root=args.results_root, env=args.env)
    except (FileNotFoundError, RuntimeError) as exc:
        sys.exit(f"Error: {exc}")


# ---------------------------------------------------------------------------
# Harmonization notes document
# ---------------------------------------------------------------------------

def _write_harmonization_notes(
    experiment_dir: Path,
    experiment: str,
    participants: list[str],
    group_map: dict[str, str],
    combined_rows: list[dict[str, Any]],
    qual_id_cols: list[str],
    latency_row_count: int,
) -> None:

    row_by_pid = {r["participant_id"]: r for r in combined_rows}

    _SOURCE_LABELS: dict[str, str] = {
        "unified_metrics_json": "unified `quant/metrics.json` (M1–M13 schema)",
        "baseline_session_json": "baseline agent session JSON (`quant/metrics_baseline_session_*.json`)",
        "ws_session_jsons": "multi-agent session JSONs (`quant/metrics/session_*.json`, aggregated)",
        "conversation_log": "CLI conversation log — metrics recovered from embedded turn blocks",
        "chatlog_estimates": "Claude.ai export token estimates (`quant/token_estimates.json`)",
        "absent": "no quant data found",
        "n/a": "human control group — no LLM session",
    }

    lines: list[str] = [
        f"# Harmonization Notes — {experiment}",
        "",
        f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "",
        "---",
        "",
        "## 1. What each collaborator logged",
        "",
    ]
    for pid in participants:
        r = row_by_pid[pid]
        src = r.get("quant_source", "?")
        label = _SOURCE_LABELS.get(src, src)
        lines += [
            f"### {pid} ({group_map[pid]})",
            f"- **Source**: {label}",
            f"- **Completeness**: `{r['quant_completeness']}`",
            f"- **Notes**: {r['quant_notes'] or '—'}",
            "",
        ]

    # Section 2: harmonization decisions — note any non-standard source handling
    non_standard = [
        pid for pid in participants
        if row_by_pid[pid].get("quant_source") not in ("unified_metrics_json", "chatlog_estimates", "n/a", "absent")
    ]
    lines += [
        "---",
        "",
        "## 2. Harmonization decisions",
        "",
        "### Unified metrics.json participants",
        "Participants using `quant/metrics.json` are read with a direct M-key mapping "
        "(M2→total_duration_s, M3→agent_duration_s, M4→human_wait_s, M5→total_tokens, "
        "M6→prompt_tokens, M7→completion_tokens, M8→total_tool_calls, M9→repair_cycles, "
        "M10→dbt_build_latency_s, M12→human_interventions, M13→estimated_cost_usd). "
        "No special mapping or estimation was required.",
        "",
    ]
    if non_standard:
        lines += [
            "### Non-standard sources",
            "",
        ]
        for pid in non_standard:
            r = row_by_pid[pid]
            lines += [
                f"**{pid}** (`{r.get('quant_source')}`): {r['quant_notes']}",
                "",
            ]

    lines += [
        "### Qual penalty columns",
        "Some criteria IDs appear twice in a participant's qual CSV (ID 31 covers two pipelines).",
        "Duplicate IDs are summed before writing to `qual_penalty_id{N}` columns.",
        "IDs absent from a participant's CSV default to 0 (no penalty recorded).",
        "",
        "---",
        "",
        "## 3. Data gaps and caveats",
        "",
    ]
    non_full = [pid for pid in participants if row_by_pid[pid]["quant_completeness"] != "full"]
    if non_full:
        for pid in non_full:
            r = row_by_pid[pid]
            lines.append(
                f"- **{pid}** (`quant_completeness={r['quant_completeness']}`): {r['quant_notes']}"
            )
    else:
        lines.append("All participants have `quant_completeness = full`.")
    lines += [
        "- **Latency comparability**: latency was measured at different wall-clock times per",
        "  participant; database state and concurrency conditions may differ.",
        "",
        "---",
        "",
        "## 4. How to read the combined CSV",
        "",
        "Each row is one participant. Columns:",
        "",
        "| Column | Description |",
        "|---|---|",
        "| `participant_id` | Schema prefix used throughout evaluation |",
        "| `group` | `agent` or `control` |",
        "| `num_sessions` | Number of agent-human conversation sessions |",
        "| `total_duration_s` | Wall-clock seconds from session start to end |",
        "| `agent_duration_s` | Seconds the agent was actively running |",
        "| `human_wait_s` | Seconds the agent spent waiting for human input |",
        "| `total_tokens` | Total LLM tokens (prompt + completion) |",
        "| `prompt_tokens` | Input/context tokens |",
        "| `completion_tokens` | Output tokens generated |",
        "| `estimated_cost_usd` | Estimated LLM inference cost in USD |",
        "| `total_tool_calls` | Number of tool calls made by the agent |",
        "| `dbt_build_latency_s` | Seconds spent executing dbt builds (see caveat above) |",
        "| `human_interventions` | Number of times the human approved/guided the agent |",
        "| `repair_cycles` | Number of self-correction iterations |",
        "| `quant_completeness` | `full` / `partial` / `absent` / `n/a` |",
        "| `quant_notes` | Free-text explanation of completeness status |",
        "| `qual_score` | 500 + sum(penalties); higher is better |",
        "| `qual_total_penalty` | Sum of all criterion penalties (negative) |",
        "| `qual_penalty_id{N}` | Penalty for QualEF criterion N (0 = no penalty) |",
        "",
        "---",
        "",
        "## 5. Participant summary",
        "",
        "| Participant | Group | Quant completeness | Qual score | Total duration (s) | Est. cost (USD) |",
        "|---|---|---|---|---|---|",
    ]

    for pid in participants:
        r = row_by_pid[pid]
        dur = f"{r['total_duration_s']:.0f}" if r["total_duration_s"] is not None else "—"
        cost = f"${r['estimated_cost_usd']:.2f}" if r["estimated_cost_usd"] is not None else "—"
        lines.append(
            f"| `{pid}` | {r['group']} | {r['quant_completeness']} "
            f"| {r['qual_score']} | {dur} | {cost} |"
        )

    lines += ["", f"Latency rows consolidated: {latency_row_count}", ""]

    notes_path = experiment_dir / f"{experiment}_harmonization_notes.md"
    notes_path.write_text("\n".join(lines))


if __name__ == "__main__":
    main()
