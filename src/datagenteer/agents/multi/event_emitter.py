"""Push node events from the synchronous graph thread to an asyncio WebSocket queue.

Usage:
    # Initialize in server.py at session start:
    import datagenteer.agents.multi.event_emitter as emitter
    emitter.init(queue, loop)

    # Emit events from any node:
    emitter.emit({"type": "agent_start", "agent": "architect", "text": "..."})
"""
import asyncio
from typing import Optional

import datagenteer.agents.multi.conversation_logger as _conv_logger

_queue: Optional[asyncio.Queue] = None
_loop: Optional[asyncio.AbstractEventLoop] = None


def init(queue: asyncio.Queue, loop: asyncio.AbstractEventLoop) -> None:
    global _queue, _loop
    _queue = queue
    _loop = loop


def reset() -> None:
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

    try:
        event_type = event.get("type", "unknown")
        agent = event.get("agent")
        content = {k: v for k, v in event.items() if k not in ("type", "agent")}
        if len(content) == 1:
            content = next(iter(content.values()))
        _conv_logger.log_event(event_type, agent, content)
    except Exception:
        pass
