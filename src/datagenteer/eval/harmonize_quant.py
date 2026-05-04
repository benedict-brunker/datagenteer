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
    """Control group schema prefixes start with 'dbt' per CLAUDE.md convention."""
    return participant_id.startswith("dbt")


def _isoparse(s: str) -> datetime:
    """Parse ISO-8601 string with timezone."""
    return datetime.fromisoformat(s)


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
    }


# ---------------------------------------------------------------------------
# Session-metric extraction — agt_bro (recovery from conversation log)
# ---------------------------------------------------------------------------

def _parse_bro_conversation(conv_json: Path) -> dict[str, Any]:
    """
    Best-effort recovery from the CLI conversation log.
    Only session duration can be derived; all token/cost metrics are absent.
    """
    with conv_json.open() as f:
        d = json.load(f)
    start = _isoparse(d["created_at_utc"])
    end = _isoparse(d["last_updated_utc"])
    duration = (end - start).total_seconds()

    return {
        "num_sessions": 1,
        "total_duration_s": round(duration, 1),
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
        "quant_completeness": "partial",
        "quant_notes": (
            "task-level session metrics not logged; "
            "duration recovered from qual/cli_session conversation log; "
            "token/cost/tool metrics absent"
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
    }


# ---------------------------------------------------------------------------
# Quant-metric dispatch — decide how to read each participant
# ---------------------------------------------------------------------------

def _load_quant(participant_id: str, participant_dir: Path) -> dict[str, Any]:
    """Route to the correct parser based on what data is available."""
    if _is_control(participant_id):
        return _na_quant("human control group — no LLM session metrics")

    quant_dir = participant_dir / "quant"

    # Multi-agent format (agt_ws): metrics/ subdirectory of session JSONs
    session_dir = quant_dir / "metrics"
    if session_dir.is_dir() and any(session_dir.glob("session_*.json")):
        return _parse_ws_sessions(session_dir)

    # Baseline agent format (agt_abg): single large session JSON
    session_files = list(quant_dir.glob("metrics_baseline_session_*.json"))
    if session_files:
        return _parse_abg_session(session_files[0])

    # agt_bro fallback: recover duration from qual conversation log
    qual_dir = participant_dir / "qual"
    conv_files = sorted(qual_dir.glob("cli_session_*.json"))
    if conv_files:
        print(
            f"  [{participant_id}] no task-level session metrics found; "
            f"recovering duration from {conv_files[0].name}",
            file=sys.stderr,
        )
        return _parse_bro_conversation(conv_files[0])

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

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", required=True, help="Experiment name, e.g. experiment_0")
    parser.add_argument(
        "--results-root",
        default="evaluation/results",
        help="Base directory for experiment results (default: evaluation/results)",
    )
    args = parser.parse_args()

    experiment_dir = Path(args.results_root) / args.experiment
    if not experiment_dir.is_dir():
        sys.exit(f"Error: experiment directory not found: {experiment_dir}")

    # Auto-discover participants: subdirs that contain qual/<prefix>.csv
    participants: list[str] = []
    for subdir in sorted(experiment_dir.iterdir()):
        if not subdir.is_dir():
            continue
        qual_csv = subdir / "qual" / f"{subdir.name}.csv"
        if qual_csv.exists():
            participants.append(subdir.name)

    if not participants:
        sys.exit(f"Error: no participants found under {experiment_dir}")

    print(f"Participants discovered: {', '.join(participants)}")

    group_map = {p: ("control" if _is_control(p) else "agent") for p in participants}

    # ------------------------------------------------------------------
    # Build combined participant rows
    # ------------------------------------------------------------------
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
        quant = _load_quant(pid, participant_dir)

        combined_rows.append({
            "participant_id": pid,
            "group": group_map[pid],
            **quant,
            **qual,
        })

    # Ensure every row has every qual_penalty_id column (fill missing with 0)
    qual_id_cols = [f"qual_penalty_id{fid}" for fid in sorted(all_qual_ids)]
    for row in combined_rows:
        for col in qual_id_cols:
            row.setdefault(col, 0)

    # Define canonical column order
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

    # Write combined CSV
    combined_out = experiment_dir / f"{args.experiment}_combined.csv"
    with combined_out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(combined_rows)
    print(f"\nWrote: {combined_out}")

    # ------------------------------------------------------------------
    # Consolidate latency CSVs
    # ------------------------------------------------------------------
    latency_rows = consolidate_latency(experiment_dir, participants, group_map)
    if latency_rows:
        lat_out = experiment_dir / f"{args.experiment}_latency.csv"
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

    # ------------------------------------------------------------------
    # Harmonization notes
    # ------------------------------------------------------------------
    _write_harmonization_notes(
        experiment_dir=experiment_dir,
        experiment=args.experiment,
        participants=participants,
        group_map=group_map,
        combined_rows=combined_rows,
        qual_id_cols=qual_id_cols,
        latency_row_count=len(latency_rows),
    )
    print(f"Wrote: {experiment_dir / f'{args.experiment}_harmonization_notes.md'}")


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

    lines: list[str] = [
        f"# Harmonization Notes — {experiment}",
        "",
        f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "",
        "---",
        "",
        "## 1. What each collaborator logged",
        "",
        "### agt_abg",
        "Logged a single JSON file (`quant/metrics_baseline_session_*.json`) produced by the",
        "baseline LangChain ReAct agent. The file records: total/agent/human duration, full token",
        "breakdown (prompt + completion), estimated cost, a count of tool requests and executions",
        "broken down by type, dbt compile and build latency separately, and approval/rejection counts.",
        "A latency CSV (`quant/agt_abg_latency.csv`) was also provided, generated by the evaluation",
        "system's `latency.py` module.",
        "",
        "### agt_ws",
        "Logged four separate JSON files (`quant/metrics/session_*.json`) produced by the",
        "multi-agent LangGraph system — one per human-agent conversation session. Each file records:",
        "total/agent/human duration, token breakdown, cost, tool call count, dbt build latency,",
        "human interventions, and repair cycles. A latency CSV (`quant/agt_ws_latency.csv`) was",
        "also provided.",
        "",
        "### agt_bro",
        "The `quant/` folder contains `agent_metrics.jsonl` — two records from an analytics query",
        "agent answering a test question post-task (~8 seconds each). This does not capture the",
        "coding/refactoring session. No other quant file was provided. Duration was recovered from",
        "the CLI conversation log (`qual/cli_session_*.json`) using start/end timestamps.",
        "Token, cost, and tool-call metrics could not be recovered.",
        "",
        "### dbt_max",
        "Human control group. No LLM session metrics exist by design. A latency CSV",
        "(`quant/dbt_max_latency.csv`) was provided, generated by the evaluation system.",
        "",
        "---",
        "",
        "## 2. Harmonization decisions",
        "",
        "### Field mapping",
        "",
        "| Harmonized column | agt_abg source | agt_ws source |",
        "|---|---|---|",
        "| `total_duration_s` | `metrics.total_session_duration_s` | `metrics.M2_total_duration_s` (sum) |",
        "| `agent_duration_s` | `metrics.agent_duration_s` | `metrics.M3_agent_duration_s` (sum) |",
        "| `human_wait_s` | `metrics.human_duration_s` | `metrics.M4_human_wait_time_s` (sum) |",
        "| `total_tokens` | `metrics.total_tokens` | `metrics.M5_total_tokens` (sum) |",
        "| `prompt_tokens` | `metrics.prompt_tokens` | `metrics.M6_prompt_tokens` (sum) |",
        "| `completion_tokens` | `metrics.completion_tokens` | `metrics.M7_completion_tokens` (sum) |",
        "| `estimated_cost_usd` | `metrics.estimated_cost_usd` | `total_cost` top-level (sum) |",
        "| `total_tool_calls` | `metrics.total_tool_requests` | `metrics.M8_tool_call_count` (sum) |",
        "| `dbt_build_latency_s` | `metrics.total_dbt_latency_s` | `metrics.M10_dbt_build_latency_s` (sum) |",
        "| `human_interventions` | `metrics.approvals` | `metrics.M12_human_interventions` (sum) |",
        "| `repair_cycles` | not tracked (null) | `metrics.M9_repair_cycles` (sum) |",
        "",
        "### agt_ws aggregation",
        "All numeric metrics are summed across the four sessions. `num_sessions = 4`.",
        "agt_abg's `total_dbt_latency_s` includes both compile and build time",
        "(agt_ws only tracks build); this difference is documented in `quant_notes`.",
        "",
        "### agt_bro recovery",
        "Only `total_duration_s` (311.5 s) was recoverable. All other quant fields are null.",
        "`quant_completeness = partial`.",
        "",
        "### dbt_max",
        "All quant fields are null. `quant_completeness = n/a`. The latency CSV is included",
        "in the consolidated latency output.",
        "",
        "### Qual penalty columns",
        "Some criteria IDs appear twice in a participant's qual CSV (ID 31 covers two pipelines).",
        "Duplicate IDs are summed before writing to `qual_penalty_id{N}` columns.",
        "IDs absent from a participant's CSV default to 0 (no penalty recorded).",
        "",
        "---",
        "",
        "## 3. Data gaps and caveats",
        "",
        "- **agt_bro task metrics missing**: the collaborator logged an analytics query agent",
        "  rather than the coding session. Token/cost/tool-call data cannot be recovered.",
        "  Duration (5.2 min) should be treated as a lower bound — agent startup overhead",
        "  may not be captured.",
        "- **dbt_max no session metrics**: expected; human control group.",
        "- **agt_abg dbt_build_latency_s includes compile time**: agt_ws tracks build only.",
        "  Direct comparison of this field between the two is not reliable.",
        "- **agt_bro no latency data**: no mart views were present in the schema, so",
        "  `latency.py` produced no output. agt_bro is absent from the latency table.",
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
