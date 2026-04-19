"""
event_emitter.py — Push node events from the synchronous graph thread to an asyncio WebSocket queue.

Usage:
    # Initialize in server.py at session start:
    import multi_agent.event_emitter as emitter
    emitter.init(queue, loop)

    # Emit events from any node:
    emitter.emit({"type": "agent_start", "agent": "architect", "text": "..."})
"""
import asyncio
from typing import Optional

import multi_agent.conversation_logger as _conv_logger

_queue: Optional[asyncio.Queue] = None
_loop: Optional[asyncio.AbstractEventLoop] = None


def init(queue: asyncio.Queue, loop: asyncio.AbstractEventLoop) -> None:
    """Call at the start of a WebSocket session to bind the queue and event loop."""
    global _queue, _loop
    _queue = queue
    _loop = loop


def reset() -> None:
    """Call at the end of a WebSocket session to prevent pushes to a closed queue."""
    global _queue, _loop
    _queue = None
    _loop = None


def emit(event: dict) -> None:
    """Safely push an event to the asyncio queue from synchronous code (graph thread).

    No-op when there is no active WebSocket session (CLI mode).
    Also records the event to the conversation transcript log.
    """
    if _queue is not None and _loop is not None and _loop.is_running():
        asyncio.run_coroutine_threadsafe(_queue.put(event), _loop)

    # Record every event to the conversation transcript (works in both server and CLI modes)
    try:
        event_type = event.get("type", "unknown")
        agent = event.get("agent")
        content = {k: v for k, v in event.items() if k not in ("type", "agent")}
        if len(content) == 1:
            content = next(iter(content.values()))
        _conv_logger.log_event(event_type, agent, content)
    except Exception:
        pass
