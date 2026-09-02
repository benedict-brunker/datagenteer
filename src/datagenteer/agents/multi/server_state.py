"""Approval synchronisation between the graph thread and WebSocket.

graph.invoke() runs in a dedicated thread and blocks at human-approval nodes;
the WebSocket handler calls submit_approval() to unblock it when the frontend responds.
"""
import threading
from typing import Optional

_approval_event = threading.Event()
_approval_result: Optional[dict] = None


def wait_for_approval(timeout: float = 300) -> Optional[dict]:
    global _approval_result
    _approval_event.clear()
    _approval_result = None
    _approval_event.wait(timeout=timeout)
    return _approval_result


def submit_approval(approved: bool, feedback: str = "") -> None:
    global _approval_result
    _approval_result = {"approved": approved, "feedback": feedback}
    _approval_event.set()
