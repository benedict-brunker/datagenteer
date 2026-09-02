"""FastAPI + WebSocket entry point for the Multi-Agent DWH Evolution System.

Start with:
    uvicorn datagenteer.agents.multi.server:app --reload --port 8000

The frontend connects via ws://localhost:8000/ws to send user messages and approval
decisions, and to receive the real-time event stream.
"""
import asyncio
import json
import threading

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from langchain_core.messages import HumanMessage

from datagenteer.agents.multi.graph import graph
from datagenteer.metrics.multi import start_session, end_session
import datagenteer.agents.multi.event_emitter as emitter
from datagenteer.agents.multi.server_state import submit_approval
from datagenteer.agents.multi.conversation_logger import init_logger, log_event, finalize_logger

app = FastAPI(title="Multi-Agent DWH Evolution API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

THREAD_ID = "web_session"


@app.get("/")
async def health():
    return {"status": "ok", "service": "Multi-Agent DWH Evolution"}


def run_graph(user_input: str, loop: asyncio.AbstractEventLoop) -> None:
    """Run graph.invoke() in a dedicated thread and push events via the event queue."""
    config = {"configurable": {"thread_id": THREAD_ID}}
    start_session(label=user_input[:60])

    try:
        graph.invoke(
            {
                "messages": [HumanMessage(content=user_input)],
                "revision_count": 0,
                "dbt_error_log": None,
                "pending_file_changes": None,
                "active_agent": "architect",
                "route_to": None,
            },
            config=config,
        )
        end_session("success")
        emitter.emit({"type": "session_end", "status": "success"})
        finalize_logger("success")
    except Exception as exc:
        end_session("error")
        emitter.emit({"type": "session_end", "status": "error", "detail": str(exc)})
        finalize_logger("error")


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()

    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_event_loop()

    emitter.init(queue, loop)

    async def sender():
        while True:
            event = await queue.get()
            try:
                await websocket.send_text(json.dumps(event, ensure_ascii=False))
            except Exception:
                break

    sender_task = asyncio.create_task(sender())

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue

            msg_type = msg.get("type")

            if msg_type == "user_message":
                user_text = msg.get("text", "").strip()
                if not user_text:
                    continue
                init_logger(session_label=user_text[:60])
                log_event("user_input", None, user_text)
                thread = threading.Thread(
                    target=run_graph,
                    args=(user_text, loop),
                    daemon=True,
                )
                thread.start()

            elif msg_type == "approval":
                approved = bool(msg.get("approved", False))
                feedback = msg.get("feedback", "")
                submit_approval(approved=approved, feedback=feedback)

    except WebSocketDisconnect:
        pass
    finally:
        sender_task.cancel()
        emitter.reset()
