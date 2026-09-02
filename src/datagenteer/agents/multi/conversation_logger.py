"""Full conversation transcript logger.

Saves every session event to a JSON file in settings.logs_dir.
Filename format: conversation_YYYYMMDD_HHMMSS.json
"""
import json
import os
from datetime import datetime, timezone
from typing import Optional

from datagenteer.config.settings import settings


class ConversationLogger:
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

        logs_dir = settings.logs_dir
        logs_dir.mkdir(parents=True, exist_ok=True)
        filepath = logs_dir / f"{self.session_id}.json"
        try:
            with filepath.open("w", encoding="utf-8") as f:
                json.dump(doc, f, indent=2, ensure_ascii=False, default=str)
            print(f"\033[96m[CONV_LOG] Transcript saved: {filepath}\033[0m")
        except Exception as exc:
            print(f"\033[91m[CONV_LOG] Failed to save transcript: {exc}\033[0m")


_current_logger: Optional[ConversationLogger] = None


def init_logger(session_label: str = "") -> ConversationLogger:
    global _current_logger
    _current_logger = ConversationLogger(session_label=session_label)
    return _current_logger


def get_logger() -> Optional[ConversationLogger]:
    return _current_logger


def log_event(event_type: str, agent: Optional[str] = None, content=None) -> None:
    try:
        if _current_logger is not None:
            _current_logger.log(event_type, agent, content)
    except Exception:
        pass


def finalize_logger(status: str = "success") -> None:
    global _current_logger
    try:
        if _current_logger is not None:
            _current_logger.finalize(status=status)
            _current_logger = None
    except Exception:
        pass
