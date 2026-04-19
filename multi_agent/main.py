"""
main.py — CLI entry point for the Multi-Agent DWH Evolution System.

Usage:
    python -m multi_agent.main

The system starts with the Architect Agent. Type your evolution request in plain English.
Type 'exit' or 'quit' to stop.
"""

from langchain_core.messages import HumanMessage
from multi_agent.graph import graph
from multi_agent.metrics import start_session, end_session
from multi_agent.conversation_logger import init_logger, log_event, finalize_logger

THREAD_ID = "multi_agent_session_v1"


def main():
    print("\033[95m" + "=" * 60 + "\033[0m")
    print("\033[95m  Multi-Agent DWH Evolution System  \033[0m")
    print("\033[95m  Agents: Architect | Developer | Analyst  \033[0m")
    print("\033[95m" + "=" * 60 + "\033[0m")
    print("Type your schema evolution request, or 'exit' to quit.\n")

    config = {"configurable": {"thread_id": THREAD_ID}}

    while True:
        try:
            user_input = input("\nYou: ").strip()
            if not user_input:
                continue
            if user_input.lower() in ("exit", "quit"):
                print("Goodbye.")
                break

            start_session(label=user_input[:60])
            init_logger(session_label=user_input[:60])
            log_event("user_input", None, user_input)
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
                end_session(status="success")
                finalize_logger("success")
            except Exception as exc:
                end_session(status="error")
                finalize_logger("error")
                print(f"\033[91m[ERROR] {exc}\033[0m")

        except KeyboardInterrupt:
            print("\nInterrupted.")
            break


if __name__ == "__main__":
    main()
