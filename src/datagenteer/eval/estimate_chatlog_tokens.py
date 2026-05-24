"""
estimate_chatlog_tokens.py

Estimates LLM token expenditure and working time for the human control
participant (dbt_max) who used Claude.ai instead of the Anthropic API for
Experiment 1 work.

Reads a Claude.ai data export (conversations.json, project docs, memory) and
computes:

  Token estimates — cumulative input/output tokens for in-scope conversations.
    floor   — conversation text only; no Claude project context injected
    ceiling — conversation text + Claude project docs/memory injected per turn
  The floor is recommended for cross-participant comparison.

  Time estimate — active working time using a session-gap heuristic.
    Sessions are delimited by idle gaps > --idle-threshold-minutes (default 60).
    Duration is whole-of-session (first message → last message per session),
    including AI response latency (the human is still "at work" waiting).

Usage (from repo root):
    poetry run python -m datagenteer.eval.estimate_chatlog_tokens \\
        --chatlogs   evaluation/results/experiment_1/dbt_max/quant/chatlogs \\
        --output-dir evaluation/results/experiment_1/dbt_max/quant \\
        [--model claude-sonnet-4-5] \\
        [--no-api] \\
        [--idle-threshold-minutes 60]

Output files (written to --output-dir):
    token_estimates.json    full per-conversation breakdown (machine-readable)
    token_estimates.md      human-readable summary for the evaluator
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Experiment window and conversation classification
# ---------------------------------------------------------------------------

EXP1_START = date(2026, 5, 9)
EXP1_END = date(2026, 5, 21)

# Conversations included in scope: must be within the window AND match this set.
# Identified by title from the export; update if Max provides additional exports.
INCLUDED_CONV_NAMES: set[str] = {
    "Synthetic data generation randomness fixes for Q3 and Q4",
    "Business question 1 experiment workflow",
}

# Per-conversation scope overrides — applied to BOTH token estimates and time estimates.
# exclude_before: ISO datetime string (UTC); messages before this timestamp are
# excluded from all calculations for that conversation.
CONVERSATION_OVERRIDES: dict[str, dict] = {
    "Synthetic data generation randomness fixes for Q3 and Q4": {
        "exclude_before": "2026-05-19T05:40:00",
        "note": (
            "First ~3 hours (02:40–05:40 UTC May 19) was pre-experiment data loading: "
            "Max re-imported revised loyalty card source CSVs into GCP and ran dbt build "
            "on behalf of all participants after a randomness fix to the synthetic data. "
            "Experiment work begins at msg 86: 'ok great lets get on with the business questions'."
        ),
    },
}

# ---------------------------------------------------------------------------
# Pricing (USD per token) — equivalent API cost, not actual Claude.ai charge
# ---------------------------------------------------------------------------

_PRICING: dict[str, dict[str, float]] = {
    "claude-sonnet-4-5": {"input": 3.00 / 1_000_000, "output": 15.00 / 1_000_000},
    "claude-sonnet-4-6": {"input": 3.00 / 1_000_000, "output": 15.00 / 1_000_000},
    "claude-3-7-sonnet-20250219": {"input": 3.00 / 1_000_000, "output": 15.00 / 1_000_000},
    "claude-3-5-sonnet-20241022": {"input": 3.00 / 1_000_000, "output": 15.00 / 1_000_000},
}
_DEFAULT_PRICING = {"input": 3.00 / 1_000_000, "output": 15.00 / 1_000_000}

# Fallback when API calibration is unavailable
_CHARS_PER_TOKEN_FALLBACK = 3.7


# ---------------------------------------------------------------------------
# Content extraction
# ---------------------------------------------------------------------------

def _blocks_to_text(blocks: list[dict]) -> str:
    """Flatten typed content blocks (text/tool_use/tool_result) to a string."""
    parts: list[str] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        t = block.get("type", "")
        if t == "text":
            parts.append(block.get("text", ""))
        elif t == "tool_use":
            parts.append(
                f"[tool_use:{block.get('name', '')}] "
                + json.dumps(block.get("input", {}), ensure_ascii=False)
            )
        elif t == "tool_result":
            rc = block.get("content", [])
            if isinstance(rc, list):
                rc_text = " ".join(
                    c.get("text", "") for c in rc if isinstance(c, dict)
                )
            else:
                rc_text = str(rc)
            parts.append(f"[tool_result:{block.get('name', '')}] {rc_text}")
    return "\n".join(p for p in parts if p)


def _build_api_messages(chat_messages: list[dict]) -> list[dict[str, str]]:
    """Convert Claude.ai chat_messages to Anthropic API message dicts."""
    result: list[dict[str, str]] = []
    for msg in chat_messages:
        role = "user" if msg.get("sender") == "human" else "assistant"
        blocks = msg.get("content", [])
        text = _blocks_to_text(blocks) if blocks else (msg.get("text") or "")
        if text.strip():
            result.append({"role": role, "content": text})
    return result


# ---------------------------------------------------------------------------
# Token calibration
# ---------------------------------------------------------------------------

def _calibrate(api_messages: list[dict], model: str) -> tuple[float, str]:
    """
    Make one count_tokens call to derive chars/token for this conversation.
    Returns (chars_per_token, method_label). Falls back gracefully on any error.
    """
    try:
        import anthropic
    except ImportError:
        print("  Warning: anthropic package not found; using fallback ratio.", file=sys.stderr)
        return _CHARS_PER_TOKEN_FALLBACK, "chars_fallback"

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("  Warning: ANTHROPIC_API_KEY not set; using fallback ratio.", file=sys.stderr)
        return _CHARS_PER_TOKEN_FALLBACK, "chars_fallback"

    try:
        client = anthropic.Anthropic(api_key=api_key)
        sample = api_messages[:4]
        if not sample:
            return _CHARS_PER_TOKEN_FALLBACK, "chars_fallback"
        result = client.messages.count_tokens(model=model, messages=sample)
        sample_chars = sum(len(m["content"]) for m in sample)
        ratio = sample_chars / max(result.input_tokens, 1)
        return ratio, "anthropic_count_tokens"
    except Exception as exc:
        print(f"  Warning: count_tokens failed ({exc}); using fallback ratio.", file=sys.stderr)
        return _CHARS_PER_TOKEN_FALLBACK, "chars_fallback"


# ---------------------------------------------------------------------------
# Per-conversation estimation
# ---------------------------------------------------------------------------

def _estimate_tokens(text: str, chars_per_token: float) -> int:
    return max(1, round(len(text) / chars_per_token))


def _estimate_conversation(
    conv: dict,
    chars_per_token: float,
    project_context_tokens: int = 0,
) -> dict[str, Any]:
    """
    Estimate cumulative input and output tokens for one conversation.

    For each assistant response at turn N, input = all prior context + optional
    project context. This reflects the real cost of long Claude.ai conversations
    where the full history is re-sent on every API call.
    """
    api_messages = _build_api_messages(conv["chat_messages"])

    human_turns = sum(1 for m in api_messages if m["role"] == "user")
    assistant_turns = sum(1 for m in api_messages if m["role"] == "assistant")

    msg_tokens = [_estimate_tokens(m["content"], chars_per_token) for m in api_messages]

    total_input = 0
    total_output = 0
    cumulative = 0

    for i, msg in enumerate(api_messages):
        t = msg_tokens[i]
        if msg["role"] == "user":
            cumulative += t
        else:
            total_input += cumulative + project_context_tokens
            total_output += t
            cumulative += t

    has_files = any(
        m.get("files") or m.get("attachments")
        for m in conv["chat_messages"]
    )

    return {
        "name": conv["name"],
        "created_at": conv["created_at"][:10],
        "updated_at": conv["updated_at"][:10],
        "human_turns": human_turns,
        "assistant_turns": assistant_turns,
        "total_messages": len(api_messages),
        "prompt_tokens": total_input,
        "completion_tokens": total_output,
        "has_file_attachments": has_files,
    }


# ---------------------------------------------------------------------------
# Session time estimation
# ---------------------------------------------------------------------------

def _estimate_session_time(
    chat_messages: list[dict],
    idle_threshold_s: float = 3600.0,
) -> dict[str, Any]:
    """
    Estimate total active working time by splitting messages into sessions.

    Sessions are delimited by gaps > idle_threshold_s between consecutive
    messages. Session duration = last_message_time - first_message_time
    (whole-of-session). AI response latency is included since the human
    is still at work while waiting for a response.
    """
    timestamps: list[datetime] = []
    for m in chat_messages:
        ts_str = m.get("created_at", "")
        if not ts_str:
            continue
        try:
            ts = datetime.fromisoformat(ts_str.rstrip("Z")).replace(tzinfo=timezone.utc)
            timestamps.append(ts)
        except ValueError:
            continue

    timestamps.sort()

    if len(timestamps) < 2:
        return {
            "sessions": [],
            "total_active_time_s": 0.0,
            "total_active_time_h": 0.0,
            "idle_threshold_s": idle_threshold_s,
        }

    sessions: list[dict] = []
    session_start = timestamps[0]
    prev = timestamps[0]

    for ts in timestamps[1:]:
        gap = (ts - prev).total_seconds()
        if gap > idle_threshold_s:
            duration_s = (prev - session_start).total_seconds()
            sessions.append({
                "start": session_start.isoformat(),
                "end": prev.isoformat(),
                "duration_s": round(duration_s, 1),
            })
            session_start = ts
        prev = ts

    duration_s = (prev - session_start).total_seconds()
    sessions.append({
        "start": session_start.isoformat(),
        "end": prev.isoformat(),
        "duration_s": round(duration_s, 1),
    })

    total_s = sum(s["duration_s"] for s in sessions)
    return {
        "sessions": sessions,
        "total_active_time_s": round(total_s, 1),
        "total_active_time_h": round(total_s / 3600, 2),
        "idle_threshold_s": idle_threshold_s,
    }


# ---------------------------------------------------------------------------
# Project context loading
# ---------------------------------------------------------------------------

def _load_project_context(chatlogs_dir: Path, as_of_date: date) -> tuple[str, int]:
    """
    Return project context (docs + memory) available as of as_of_date.
    Docs are included only if their upload date <= as_of_date.
    """
    parts: list[str] = []
    proj_dir = chatlogs_dir / "projects"

    for proj_file in sorted(proj_dir.glob("*.json")):
        if "Zone.Identifier" in proj_file.name:
            continue
        with proj_file.open() as f:
            proj = json.load(f)
        if proj.get("is_starter_project"):
            continue
        for doc in proj.get("docs", []):
            doc_date_str = doc.get("created_at", "")
            if not doc_date_str:
                continue
            doc_date = datetime.fromisoformat(doc_date_str).date()
            if doc_date <= as_of_date:
                content = doc.get("content", "")
                if content:
                    parts.append(f"=== {doc.get('filename', 'doc')} ===\n{content}")
        break  # capstone project only

    mem_file = chatlogs_dir / "memories.json"
    if mem_file.exists():
        with mem_file.open() as f:
            memories = json.load(f)
        for entry in memories:
            for _, text in entry.get("project_memories", {}).items():
                parts.append(f"=== project_memory ===\n{text}")

    combined = "\n\n".join(parts)
    return combined, len(combined)


# ---------------------------------------------------------------------------
# Main run
# ---------------------------------------------------------------------------

def run(
    chatlogs_dir: Path,
    output_dir: Path,
    model: str = "claude-sonnet-4-5",
    use_api: bool = True,
    idle_threshold_minutes: float = 60.0,
) -> None:
    chatlogs_dir = Path(chatlogs_dir)
    output_dir = Path(output_dir)

    with (chatlogs_dir / "conversations.json").open() as f:
        conversations: list[dict] = json.load(f)

    # Classify all conversations
    included: list[dict] = []
    all_summary: list[dict] = []

    for conv in conversations:
        start_d = datetime.fromisoformat(conv["created_at"]).date()
        end_d = datetime.fromisoformat(conv["updated_at"]).date()
        in_window = (start_d <= EXP1_END) and (end_d >= EXP1_START)
        is_relevant = conv["name"] in INCLUDED_CONV_NAMES

        if in_window and is_relevant:
            status = "include"
            reason = "within experiment window and experiment-relevant"
        elif not in_window:
            status = "exclude"
            reason = f"outside experiment window ({EXP1_START} – {EXP1_END})"
        else:
            status = "exclude"
            reason = "not directly experiment-relevant"

        msgs = conv["chat_messages"]
        all_summary.append({
            "name": conv["name"],
            "created_at": conv["created_at"][:10],
            "updated_at": conv["updated_at"][:10],
            "messages": len(msgs),
            "human_chars": sum(len(m.get("text") or "") for m in msgs if m.get("sender") == "human"),
            "asst_chars": sum(len(m.get("text") or "") for m in msgs if m.get("sender") == "assistant"),
            "classification": status,
            "classification_reason": reason,
        })

        if status == "include":
            included.append(conv)

    if not included:
        print("No conversations matched the experiment window. Nothing to estimate.", file=sys.stderr)
        return

    print(f"Conversations in scope ({len(included)}):")
    for c in included:
        print(f"  - {c['name']} ({c['created_at'][:10]} → {c['updated_at'][:10]}, {len(c['chat_messages'])} msgs)")

    # Calibrate chars/token from the first included conversation
    sample_messages = _build_api_messages(included[0]["chat_messages"])
    if use_api:
        print(f"Calibrating via Anthropic count_tokens (model: {model})…")
        chars_per_token, calibration_method = _calibrate(sample_messages, model)
        print(f"  {chars_per_token:.3f} chars/token ({calibration_method})")
    else:
        chars_per_token = _CHARS_PER_TOKEN_FALLBACK
        calibration_method = "chars_fallback"
        print(f"API skipped; using fallback: {chars_per_token} chars/token")

    # Apply scope overrides: filter messages before the cutoff timestamp.
    # This affects BOTH token estimates and time estimates — messages outside
    # experiment scope should not be counted for either.
    filtered_included: list[tuple[dict, dict]] = []
    for conv in included:
        override = CONVERSATION_OVERRIDES.get(conv["name"], {})
        if override.get("exclude_before"):
            cutoff = datetime.fromisoformat(override["exclude_before"]).replace(tzinfo=timezone.utc)
            original_n = len(conv["chat_messages"])
            kept = [
                m for m in conv["chat_messages"]
                if datetime.fromisoformat(m["created_at"].rstrip("Z")).replace(tzinfo=timezone.utc) >= cutoff
            ]
            excluded_n = original_n - len(kept)
            print(
                f"  Scope override ({conv['name'][:45]}): "
                f"excluded {excluded_n}/{original_n} messages before {override['exclude_before']} UTC"
            )
            filtered_included.append(({**conv, "chat_messages": kept}, override))
        else:
            filtered_included.append((conv, {}))

    # Floor estimate
    print("Computing floor estimates (no project context)…")
    floor_convs = [_estimate_conversation(c, chars_per_token) for c, _ in filtered_included]

    # Ceiling estimate
    print("Computing ceiling estimates (with project context)…")
    ceiling_convs = []
    for conv, _ in filtered_included:
        conv_start = datetime.fromisoformat(conv["created_at"]).date()
        _, ctx_chars = _load_project_context(chatlogs_dir, as_of_date=conv_start)
        ctx_tokens = round(ctx_chars / chars_per_token)
        print(f"  {conv['name'][:55]}: +{ctx_tokens:,} tokens/turn project context")
        result = _estimate_conversation(conv, chars_per_token, project_context_tokens=ctx_tokens)
        result["project_context_tokens_per_turn"] = ctx_tokens
        ceiling_convs.append(result)

    # Session time estimate
    idle_threshold_s = idle_threshold_minutes * 60.0
    print(f"Estimating working time (idle threshold: {idle_threshold_minutes:.0f} min)…")
    time_convs: list[dict] = []
    for conv, override in filtered_included:
        t = _estimate_session_time(conv["chat_messages"], idle_threshold_s=idle_threshold_s)
        n_sessions = len(t["sessions"])
        print(
            f"  {conv['name'][:55]}: {n_sessions} session(s), "
            f"{t['total_active_time_h']:.2f} h"
        )
        entry = {"name": conv["name"], **t}
        if override:
            entry["override_applied"] = override
        time_convs.append(entry)
    total_active_s = sum(c["total_active_time_s"] for c in time_convs)
    time_estimate = {
        "idle_threshold_s": idle_threshold_s,
        "total_active_time_s": round(total_active_s, 1),
        "total_active_time_h": round(total_active_s / 3600, 2),
        "conversations": time_convs,
    }

    pricing = _PRICING.get(model, _DEFAULT_PRICING)

    def _agg(conv_results: list[dict]) -> dict[str, Any]:
        p = sum(r["prompt_tokens"] for r in conv_results)
        c = sum(r["completion_tokens"] for r in conv_results)
        cost = p * pricing["input"] + c * pricing["output"]
        return {
            "prompt_tokens": p,
            "completion_tokens": c,
            "total_tokens": p + c,
            "estimated_cost_usd": round(cost, 4),
        }

    output_data = {
        "schema_prefix": "dbt_max",
        "model_assumed": model,
        "chars_per_token_used": round(chars_per_token, 3),
        "calibration_method": calibration_method,
        "experiment_window": {"start": str(EXP1_START), "end": str(EXP1_END)},
        "recommended_estimate": "floor",
        "time_estimate": time_estimate,
        "floor": {
            "description": "Conversation text only — no Claude project context injected per turn",
            **_agg(floor_convs),
            "conversations": floor_convs,
        },
        "ceiling": {
            "description": "Conversation text + Claude project docs/memory injected per turn",
            **_agg(ceiling_convs),
            "conversations": ceiling_convs,
        },
        "all_conversations_summary": all_summary,
        "caveats": [
            "Model not recorded in Claude.ai export; assumed based on Claude Pro plan and usage dates",
            "File attachment content not recoverable from export — input tokens understated for conversations with uploads",
            "Server-side tool definitions not counted — minor additional overhead",
            "Claude.ai charges a flat subscription; estimated_cost_usd reflects equivalent API cost, not actual charge",
            "Project context injection unconfirmed — floor assumes no injection (lower bound); ceiling assumes all included conversations were inside the Claude project",
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    json_out = output_dir / "token_estimates.json"
    json_out.write_text(json.dumps(output_data, indent=2, ensure_ascii=False))
    print(f"\nWrote: {json_out}")

    _write_markdown(output_data, output_dir / "token_estimates.md")
    print(f"Wrote: {output_dir / 'token_estimates.md'}")

    f = output_data["floor"]
    c = output_data["ceiling"]
    print("\n=== Summary ===")
    print(f"Floor   — prompt: {f['prompt_tokens']:>10,}  completion: {f['completion_tokens']:>8,}  cost: ${f['estimated_cost_usd']:.4f}")
    print(f"Ceiling — prompt: {c['prompt_tokens']:>10,}  completion: {c['completion_tokens']:>8,}  cost: ${c['estimated_cost_usd']:.4f}")


# ---------------------------------------------------------------------------
# Markdown report
# ---------------------------------------------------------------------------

def _write_markdown(data: dict, path: Path) -> None:
    lines: list[str] = [
        "# Token Expenditure Estimate — dbt_max (Experiment 1)",
        "",
        f"Generated: {data['generated_at'][:19]}Z  ",
        f"Model assumed: `{data['model_assumed']}`  ",
        f"Calibration: {data['calibration_method']} ({data['chars_per_token_used']:.3f} chars/token)  ",
        f"Experiment window: {data['experiment_window']['start']} → {data['experiment_window']['end']}",
        "",
        "---",
        "",
        "## Summary",
        "",
        "| Estimate | Prompt tokens | Completion tokens | Total | Equiv. API cost |",
        "|----------|:------------:|:-----------------:|:-----:|:---------------:|",
    ]
    for key, label in [
        ("floor", "Floor (no project context)"),
        ("ceiling", "Ceiling (+ project context)"),
    ]:
        d = data[key]
        lines.append(
            f"| {label} | {d['prompt_tokens']:,} | {d['completion_tokens']:,} "
            f"| {d['total_tokens']:,} | ${d['estimated_cost_usd']:.4f} |"
        )

    rec = data["floor"]
    lines += [
        "",
        f"**Recommended figure** (floor, conservative): "
        f"`prompt_tokens={rec['prompt_tokens']:,}`, "
        f"`completion_tokens={rec['completion_tokens']:,}`, "
        f"`estimated_cost_usd={rec['estimated_cost_usd']:.4f}`",
        "",
        "---",
        "",
        "## Time Estimate",
        "",
    ]

    te = data.get("time_estimate", {})
    idle_min = int(te.get("idle_threshold_s", 3600) / 60)
    total_h = te.get("total_active_time_h", 0.0)
    total_s = te.get("total_active_time_s", 0.0)
    total_hm = f"{int(total_s // 3600)}h {int((total_s % 3600) // 60)}m"
    lines += [
        f"**Total estimated active time: {total_hm} ({total_h:.2f} h)**  ",
        f"Idle threshold: {idle_min} min — gaps longer than this split a session.  ",
        "Session duration is whole-of-session (first → last message); AI response latency included.",
        "",
        "| Conversation | Sessions | Total active time |",
        "|-------------|:--------:|:-----------------:|",
    ]
    for c in te.get("conversations", []):
        c_total_s = c.get("total_active_time_s", 0.0)
        c_hm = f"{int(c_total_s // 3600)}h {int((c_total_s % 3600) // 60)}m"
        lines.append(f"| {c['name']} | {len(c['sessions'])} | {c_hm} |")

    for c in te.get("conversations", []):
        if not c.get("sessions"):
            continue
        lines += ["", f"**{c['name']}** sessions:"]
        if c.get("override_applied"):
            ov = c["override_applied"]
            lines.append("")
            lines.append(
                f"> **Override applied** — messages before `{ov.get('exclude_before')} UTC` excluded. "
                f"{ov.get('note', '')}"
            )
        lines.append("")
        lines.append("| # | Start | End | Duration |")
        lines.append("|:-:|-------|-----|:--------:|")
        for i, s in enumerate(c["sessions"], 1):
            dur_s = s["duration_s"]
            dur_hm = f"{int(dur_s // 3600)}h {int((dur_s % 3600) // 60)}m"
            start = s["start"][:16].replace("T", " ")
            end = s["end"][:16].replace("T", " ")
            lines.append(f"| {i} | {start} | {end} | {dur_hm} |")

    lines += [
        "",
        "---",
        "",
        "## Conversations included",
        "",
    ]

    for est_key, label in [("floor", "Floor"), ("ceiling", "Ceiling")]:
        lines += [f"### {label}", ""]
        lines.append("| Conversation | Dates | Assistant turns | Prompt tokens | Completion tokens | File uploads |")
        lines.append("|-------------|-------|:--------------:|:-------------:|:-----------------:|:------------:|")
        for c in data[est_key]["conversations"]:
            files = "yes" if c.get("has_file_attachments") else "no"
            ctx_note = (
                f" (+{c['project_context_tokens_per_turn']:,}/turn proj ctx)"
                if "project_context_tokens_per_turn" in c
                else ""
            )
            lines.append(
                f"| {c['name']} | {c['created_at']} → {c['updated_at']} "
                f"| {c['assistant_turns']}{ctx_note} | {c['prompt_tokens']:,} "
                f"| {c['completion_tokens']:,} | {files} |"
            )
        lines.append("")

    lines += [
        "---",
        "",
        "## All conversations (classification)",
        "",
        "| # | Name | Dates | Msgs | Classification |",
        "|---|------|-------|:----:|----------------|",
    ]
    for i, c in enumerate(data["all_conversations_summary"]):
        lines.append(
            f"| {i} | {c['name']} | {c['created_at']} → {c['updated_at']} "
            f"| {c['messages']} | **{c['classification']}** — {c['classification_reason']} |"
        )

    lines += [
        "",
        "---",
        "",
        "## Caveats",
        "",
    ]
    for caveat in data["caveats"]:
        lines.append(f"- {caveat}")

    path.write_text("\n".join(lines))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--chatlogs",
        required=True,
        help="Path to chatlogs/ directory from Claude.ai data export",
    )
    parser.add_argument(
        "--output-dir",
        required=True,
        help="Directory for token_estimates.json and token_estimates.md",
    )
    parser.add_argument(
        "--model",
        default="claude-sonnet-4-5",
        help="Claude model assumed for pricing and calibration (default: claude-sonnet-4-5)",
    )
    parser.add_argument(
        "--no-api",
        action="store_true",
        help="Skip API calibration; use %.1f chars/token fallback" % _CHARS_PER_TOKEN_FALLBACK,
    )
    parser.add_argument(
        "--idle-threshold-minutes",
        type=float,
        default=60.0,
        metavar="MINUTES",
        help="Gaps longer than this (minutes) between messages split a session (default: 60)",
    )
    args = parser.parse_args()

    try:
        run(
            chatlogs_dir=Path(args.chatlogs),
            output_dir=Path(args.output_dir),
            model=args.model,
            use_api=not args.no_api,
            idle_threshold_minutes=args.idle_threshold_minutes,
        )
    except (FileNotFoundError, RuntimeError) as exc:
        sys.exit(f"Error: {exc}")


if __name__ == "__main__":
    main()
