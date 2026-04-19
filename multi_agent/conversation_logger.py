"""
conversation_logger.py — Full conversation transcript logger.

Saves every session event to a JSON file in the logs/ directory at repo root.
Filename format: conversation_YYYYMMDD_HHMMSS.json

Uses the same singleton pattern as metrics.py.
"""
import json
import os
from datetime import datetime, timezone
from typing import Optional

LOGS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
os.makedirs(LOGS_DIR, exist_ok=True)


class ConversationLogger:
    """Records all events for a single graph.invoke() session."""

    def __init__(self, session_label: str = ""):
        now = datetime.now(timezone.utc)
        self.session_id = f"conversation_{now.strftime('%Y%m%d_%H%M%S')}"
        self.label = session_label
        self.start_time = now.isoformat()
        self.end_time: Optional[str] = None
        self.user_input = session_label
        self.events: list = []
        self._finalized = False

    def log(self, event_type: str, agent: Optional[str], content) -> None:
        """Append a single event to the transcript. Never raises."""
        try:
            self.events.append({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "event_type": event_type,
                "agent": agent,
                "content": content,
            })
        except Exception:
            pass

    def finalize(self, status: str = "success") -> None:
        """Write the full transcript to a JSON file. Never raises."""
        if self._finalized:
            return
        self._finalized = True
        self.end_time = datetime.now(timezone.utc).isoformat()

        doc = {
            "session_id": self.session_id,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "user_input": self.user_input,
            "status": status,
            "events": self.events,
        }

        filepath = os.path.join(LOGS_DIR, f"{self.session_id}.json")
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(doc, f, indent=2, ensure_ascii=False, default=str)
            print(f"\033[96m[CONV_LOG] Transcript saved: {filepath}\033[0m")
        except Exception as exc:
            print(f"\033[91m[CONV_LOG] Failed to save transcript: {exc}\033[0m")


# Global singleton — set before graph.invoke(); read by each node
_current_logger: Optional[ConversationLogger] = None


def init_logger(session_label: str = "") -> ConversationLogger:
    """Create a new ConversationLogger for the current session."""
    global _current_logger
    _current_logger = ConversationLogger(session_label=session_label)
    return _current_logger


def get_logger() -> Optional[ConversationLogger]:
    return _current_logger


def log_event(event_type: str, agent: Optional[str] = None, content=None) -> None:
    """Append an event to the active session. No-op if no session is active."""
    try:
        if _current_logger is not None:
            _current_logger.log(event_type, agent, content)
    except Exception:
        pass


def finalize_logger(status: str = "success") -> None:
    """Write the active session transcript and reset the singleton."""
    global _current_logger
    try:
        if _current_logger is not None:
            _current_logger.finalize(status=status)
            _current_logger = None
    except Exception:
        pass
