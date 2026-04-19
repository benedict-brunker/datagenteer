"""
metrics.py — Observability metrics collector.

Records execution time, LLM token usage, tool calls, and cost for each graph node.
Data is written to JSON files for consumption by the frontend dashboard.
"""
import json
import os
import time
from datetime import datetime, timezone
from typing import Optional


MODEL_PRICING = {
    "gpt-4-turbo": {"prompt": 10.0, "completion": 30.0},
    "gpt-4o-mini": {"prompt": 0.15, "completion": 0.60},
}

METRICS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "metrics")
os.makedirs(METRICS_DIR, exist_ok=True)


class SessionMetrics:
    """Collect metrics for a single graph.invoke() session."""

    def __init__(self, session_label: str = ""):
        self.session_id = f"session_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')}"
        self.label = session_label
        self.start_time = time.monotonic()
        self.start_timestamp = datetime.now(timezone.utc).isoformat()
        self.nodes: list[dict] = []
        self._current_node: Optional[dict] = None

    def enter_node(self, node_name: str):
        """Call at the entry point of a node function."""
        self._current_node = {
            "node": node_name,
            "entry": round(time.monotonic() - self.start_time, 3),
            "exit": None,
            "tokens": {"prompt": 0, "completion": 0},
            "model": None,
            "cost": 0.0,
            "tool_calls": [],
        }

    def record_llm_call(self, model: str, prompt_tokens: int, completion_tokens: int):
        """Call after each LLM invoke. Extract data from response.usage_metadata."""
        if self._current_node is None:
            return
        self._current_node["model"] = model
        self._current_node["tokens"]["prompt"] += prompt_tokens
        self._current_node["tokens"]["completion"] += completion_tokens
        # Calculate cost
        pricing = MODEL_PRICING.get(model, {"prompt": 10.0, "completion": 30.0})
        cost = (prompt_tokens * pricing["prompt"] + completion_tokens * pricing["completion"]) / 1_000_000
        self._current_node["cost"] += round(cost, 6)

    def record_tool_call(self, tool_name: str):
        """Record a tool call."""
        if self._current_node:
            self._current_node["tool_calls"].append(tool_name)

    def exit_node(self):
        """Call at the exit point of a node function."""
        if self._current_node:
            self._current_node["exit"] = round(time.monotonic() - self.start_time, 3)
            self._current_node["cost"] = round(self._current_node["cost"], 6)
            self.nodes.append(self._current_node)
            self._current_node = None

    def finalize(self, status: str = "success") -> dict:
        """End the session, write the JSON file, and return the summary."""
        total_duration = round(time.monotonic() - self.start_time, 3)
        total_tokens = sum(n["tokens"]["prompt"] + n["tokens"]["completion"] for n in self.nodes)
        total_cost = round(sum(n["cost"] for n in self.nodes), 6)

        # ── Derived evaluation metrics ──

        # M4: Human Wait Time — sum of human_review and human_file_review node durations
        human_nodes = {"human_review", "human_file_review"}
        human_wait_time = round(sum(
            (n["exit"] or 0) - n["entry"]
            for n in self.nodes
            if n["node"] in human_nodes and n["exit"] is not None
        ), 3)

        # M3: Agent Duration — total duration minus human wait time
        agent_duration = round(total_duration - human_wait_time, 3)

        # M6/M7: Token breakdown
        prompt_tokens = sum(n["tokens"]["prompt"] for n in self.nodes)
        completion_tokens = sum(n["tokens"]["completion"] for n in self.nodes)

        # M8: Tool Call Count
        tool_call_count = sum(len(n["tool_calls"]) for n in self.nodes)

        # M9: Repair Cycles — count developer→analyst transitions in node sequence.
        # The first transition is the initial validation pass (not a repair).
        # Each subsequent transition is one repair cycle.
        repair_cycles = 0
        for i in range(len(self.nodes) - 1):
            if self.nodes[i]["node"] == "developer" and self.nodes[i + 1]["node"] == "analyst":
                repair_cycles += 1
        if repair_cycles > 0:
            repair_cycles -= 1

        # M10: dbt Build Latency — total duration of analyst nodes that called run_dbt_build
        dbt_build_latency = round(sum(
            (n["exit"] or 0) - n["entry"]
            for n in self.nodes
            if n["node"] == "analyst" and "run_dbt_build" in n["tool_calls"] and n["exit"] is not None
        ), 3)

        # M11: Step Count
        step_count = len(self.nodes)

        # M12: Human Interventions — count of human review nodes
        human_interventions = sum(1 for n in self.nodes if n["node"] in human_nodes)

        result = {
            "id": self.session_id,
            "label": self.label,
            "timestamp": self.start_timestamp,
            "status": status,
            # Raw totals (backward-compatible)
            "total_tokens": total_tokens,
            "total_cost": total_cost,
            "total_duration_s": total_duration,
            # Evaluation metrics (M-series)
            "metrics": {
                "M1_task_completion": 1 if status == "success" else 0,
                "M2_total_duration_s": total_duration,
                "M3_agent_duration_s": agent_duration,
                "M4_human_wait_time_s": human_wait_time,
                "M5_total_tokens": total_tokens,
                "M6_prompt_tokens": prompt_tokens,
                "M7_completion_tokens": completion_tokens,
                "M8_tool_call_count": tool_call_count,
                "M9_repair_cycles": repair_cycles,
                "M10_dbt_build_latency_s": dbt_build_latency,
                "M11_step_count": step_count,
                "M12_human_interventions": human_interventions,
            },
            # Full node detail
            "nodes": self.nodes,
        }

        # Write JSON
        filepath = os.path.join(METRICS_DIR, f"{self.session_id}.json")
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2, ensure_ascii=False)
            print(f"\033[96m[METRICS] Session saved: {filepath}\033[0m")
        except Exception as exc:
            print(f"\033[91m[METRICS] Failed to save: {exc}\033[0m")
        return result


# Global singleton — set before graph.invoke(); read by each node
_current_session: Optional[SessionMetrics] = None


def start_session(label: str = "") -> SessionMetrics:
    global _current_session
    _current_session = SessionMetrics(session_label=label)
    return _current_session


def get_session() -> Optional[SessionMetrics]:
    return _current_session


def end_session(status: str = "success") -> Optional[dict]:
    global _current_session
    if _current_session:
        result = _current_session.finalize(status=status)
        _current_session = None
        return result
    return None
