from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional



#estimated API pricing per 1M tokens. This is manual entry, it should be checked and updated as needed when models or pricing change.
MODEL_PRICING = {
    "gpt-4o": {
        "prompt": 5.00,
        "completion": 15.00,
    },
    "gpt-4o-mini": {
        "prompt": 0.15,
        "completion": 0.60,
    },
}


def _project_root() -> Path:
    # baseline_agent/app/metrics/baseline_metrics.py
    return Path(__file__).resolve().parents[2]

def _metrics_dir() -> Path:
    path = _project_root() / "outputs" / "logs" / "metrics"
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class BaselineSessionMetrics:
    session_label: str = ""
    session_id: str = field(
        default_factory=lambda: f"baseline_session_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')}"
    )
    started_at_iso: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    # timing
    _session_start_monotonic: float = field(default_factory=time.monotonic, init=False)
    _last_agent_response_monotonic: Optional[float] = field(default=None, init=False)
    #_human_review_start_monotonic: Optional[float] = field(default=None, init=False) ##old logic
    _compile_start_monotonic: Optional[float] = field(default=None, init=False)
    _build_start_monotonic: Optional[float] = field(default=None, init=False)

    total_human_duration_s: float = 0.0
    total_compile_latency_s: float = 0.0
    total_build_latency_s: float = 0.0

    # token + cost
    model_name: Optional[str] = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0

    # human decisions
    approvals: int = 0
    rejections: int = 0
    guidance_turns: int = 0

    # proposal iterations
    proposal_iterations: int = 0

    # tool usage
    total_tool_requests: int = 0
    tool_request_counts: Dict[str, int] = field(default_factory=dict)

    total_tool_executions: int = 0
    tool_execution_counts: Dict[str, int] = field(default_factory=dict)

    # final outcome
    final_task_status: str = "in_progress"

    # event log for debugging or later analysis
    events: List[dict] = field(default_factory=list)

    def _now_offset_s(self) -> float:
        return round(time.monotonic() - self._session_start_monotonic, 3)

    def record_event(self, event_type: str, **details) -> None:
        self.events.append(
            {
                "t_s": self._now_offset_s(),
                "event": event_type,
                "details": details,
            }
        )

    #-------------------------Human timing -----------------

##### OLD LOGIC
    # def start_human_review(self, reason: str = "") -> None:
    #     if self._human_review_start_monotonic is None:
    #         self._human_review_start_monotonic = time.monotonic()
    #         self.record_event("human_review_started", reason=reason)

    # def end_human_review(self, outcome: str = "") -> None:
    #     if self._human_review_start_monotonic is None:
    #         return

    #     duration = time.monotonic() - self._human_review_start_monotonic
    #     self.total_human_duration_s += duration
    #     self._human_review_start_monotonic = None
    #     self.record_event(
    #         "human_review_finished",
    #         outcome=outcome,
    #         duration_s=round(duration, 3),
    #     )
#####  END OLD LOGIC

    def mark_agent_response_finished(self) -> None:
        self._last_agent_response_monotonic = time.monotonic()
        self.record_event("agent_response_finished")

    def record_human_response_time(self, reason: str = "human_input") -> None:
        if self._last_agent_response_monotonic is None:
            return

        duration = time.monotonic() - self._last_agent_response_monotonic
        self.total_human_duration_s += duration
        self._last_agent_response_monotonic = None

        self.record_event(
            "human_response_time_recorded",
            reason=reason,
            duration_s=round(duration, 3),
        )


    # ---------------------Tokens + cost-------------------------

    def record_llm_usage(
        self,
        model_name: str,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> None:
        self.model_name = model_name
        self.prompt_tokens += int(prompt_tokens or 0)
        self.completion_tokens += int(completion_tokens or 0)
        self.total_tokens = self.prompt_tokens + self.completion_tokens

        pricing = MODEL_PRICING.get(model_name)

        if pricing is None:
            if model_name.startswith("gpt-4o-mini"):
                pricing = MODEL_PRICING.get("gpt-4o-mini")
            elif model_name.startswith("gpt-4o"):
                pricing = MODEL_PRICING.get("gpt-4o")

        if pricing:
            cost = (
                self.prompt_tokens * pricing["prompt"]
                + self.completion_tokens * pricing["completion"]
            ) / 1_000_000
            self.estimated_cost_usd = round(cost, 6)

        self.record_event(
            "llm_usage_recorded",
            model_name=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=self.total_tokens,
            estimated_cost_usd=self.estimated_cost_usd,
        )


    # --------------------------------dbt timing----------------------------------

    def start_dbt_compile(self, select: Optional[str] = None) -> None:
        self._compile_start_monotonic = time.monotonic()
        self.record_event("dbt_compile_started", select=select)

    def end_dbt_compile(self, success: bool, select: Optional[str] = None) -> None:
        if self._compile_start_monotonic is None:
            return

        duration = time.monotonic() - self._compile_start_monotonic
        self.total_compile_latency_s += duration
        self._compile_start_monotonic = None
        self.record_event(
            "dbt_compile_finished",
            success=success,
            select=select,
            duration_s=round(duration, 3),
        )

    def start_dbt_build(self, select: Optional[str] = None) -> None:
        self._build_start_monotonic = time.monotonic()
        self.record_event("dbt_build_started", select=select)

    def end_dbt_build(self, success: bool, select: Optional[str] = None) -> None:
        if self._build_start_monotonic is None:
            return

        duration = time.monotonic() - self._build_start_monotonic
        self.total_build_latency_s += duration
        self._build_start_monotonic = None
        self.record_event(
            "dbt_build_finished",
            success=success,
            select=select,
            duration_s=round(duration, 3),
        )


    # ---------------------------------Human decisions---------------------------------

    def record_approval(self) -> None:
        self.approvals += 1
        self.record_event("approval_recorded", approvals=self.approvals)

    def record_rejection(self) -> None:
        self.rejections += 1
        self.record_event("rejection_recorded", rejections=self.rejections)

    def record_guidance_turn(self) -> None:
        self.guidance_turns += 1
        self.record_event(
            "guidance_turn_recorded",
            guidance_turns=self.guidance_turns,
        )

    ### iterations
    def record_proposal_iteration(self) -> None:
        self.proposal_iterations += 1
        self.record_event(
            "proposal_iteration_recorded",
            proposal_iterations=self.proposal_iterations,
        )


    # ---------------------------------Tool usage---------------------------------

    def record_tool_request(self, tool_name: str) -> None:
        clean_name = (tool_name or "").strip() or "unknown_tool"
        self.total_tool_requests += 1
        self.tool_request_counts[clean_name] = self.tool_request_counts.get(clean_name, 0) + 1
        self.record_event(
            "tool_request_recorded",
            tool_name=clean_name,
            total_tool_requests=self.total_tool_requests,
        )


    def record_tool_execution(self, tool_name: str) -> None:
        clean_name = (tool_name or "").strip() or "unknown_tool"
        self.total_tool_executions += 1
        self.tool_execution_counts[clean_name] = self.tool_execution_counts.get(clean_name, 0) + 1
        self.record_event(
            "tool_execution_recorded",
            tool_name=clean_name,
            total_tool_executions=self.total_tool_executions,
        )


    # --------------------------------Finalise----------------------------------

    def finalize(self, final_task_status: str) -> dict:
        total_session_duration_s = time.monotonic() - self._session_start_monotonic
        agent_duration_s = total_session_duration_s - self.total_human_duration_s
        total_dbt_latency_s = self.total_compile_latency_s + self.total_build_latency_s

        self.final_task_status = final_task_status
        self.record_event("session_finalized", final_task_status=final_task_status)

        result = {
            "session_id": self.session_id,
            "session_label": self.session_label,
            "started_at": self.started_at_iso,
            "ended_at": datetime.now(timezone.utc).isoformat(),
            "final_task_status": self.final_task_status,
            "metrics": {
                "M1_task_completion": 1 if self.final_task_status == "success" else 0,
                "M2_total_duration_s": round(total_session_duration_s, 3),
                "M3_agent_duration_s": round(agent_duration_s, 3),
                "M4_human_duration_s": round(self.total_human_duration_s, 3),
                "M5_total_tokens": self.total_tokens,
                "M6_prompt_tokens": self.prompt_tokens,
                "M7_completion_tokens": self.completion_tokens,
                "M8_tool_call_count": self.total_tool_executions,                
                "M10_dbt_total_latency_s": round(total_dbt_latency_s, 3),
                "M12_human_interventions": (self.approvals + self.rejections + self.guidance_turns),
                "M13_estimated_cost_usd": round(self.estimated_cost_usd, 6),
                "EX1_dbt_compile_latency_s": round(self.total_compile_latency_s, 3),
                "EX2_dbt_build_latency_s": round(self.total_build_latency_s, 3),
                "EX3_human_approvals": self.approvals,
                "EX4_human_rejections": self.rejections,
                "EX5_human_guidance_turns": self.guidance_turns,
                "EX6_proposal_iterations": self.proposal_iterations,
                "EX7_total_tool_requests": self.total_tool_requests,
                "EX8_tool_request_types": dict(sorted(self.tool_request_counts.items())),
                "EX9_tool_execution_types": dict(sorted(self.tool_execution_counts.items())),
            },
            "events": self.events,
        }

        output_path = _metrics_dir() / f"{self.session_id}.json"
        with output_path.open("w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)

        return result


_current_session: Optional[BaselineSessionMetrics] = None


##-----------------------------session helpers-----------------------------

def start_metrics_session(session_label: str = "") -> BaselineSessionMetrics:
    """
    Create and register a new metrics session for the current CLI run

    This resets the global in-memory session reference and returns the new
    BaselineSessionMetrics object so the caller can begin tracking metrics.
    """
    global _current_session
    _current_session = BaselineSessionMetrics(session_label=session_label)
    return _current_session


def get_metrics_session() -> Optional[BaselineSessionMetrics]:
    """
    Return the currently active metrics session, if one exists

    This is used by the CLI and tool functions to record metrics against the
    same in-memory session during a run.
    """
    return _current_session


def end_metrics_session(final_task_status: str) -> Optional[dict]:
    """
    Finalise the active metrics session and clear the global reference

    If a session is active, this function:
    - computes the final derived metrics
    - writes the session output to disk
    - clears the in-memory session reference
    - returns the final metrics payload

    Returns None when no active metrics session exists.
    """
    global _current_session
    if _current_session is None:
        return None

    result = _current_session.finalize(final_task_status=final_task_status)
    _current_session = None
    return result