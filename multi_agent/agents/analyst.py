import os

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage
from langgraph.prebuilt import ToolNode

from multi_agent.state import AgentState, normalize_messages_for_llm
from multi_agent.utils import invoke_with_retry
from multi_agent.tools.dbt_executor import run_dbt_build, run_dbt_compile

_SYSTEM_PROMPT = SystemMessage(content="""You are the **Analyst Agent** in a multi-agent Data Warehouse Evolution system.

Your responsibility is VALIDATION: run dbt builds, interpret the logs, and decide what happens next.

=== YOUR TOOLS ===
- `run_dbt_compile(select)` : Fast syntax/Jinja check (no DB writes). Use first.
- `run_dbt_build(select, full_refresh)` : Full materialisation build + tests.

=== WORKFLOW ===
1. Scan the conversation history to identify which model files were modified by the Developer.
   Build a targeted `--select` flag (e.g. `dbt build --select s_dim_customers+ s_dim_products+`).
   NEVER run a full, unparameterized `dbt build` or `dbt run` — always pass `--select`.
2. First call `run_dbt_compile(select=<targeted_select>)` to catch syntax errors cheaply.
   - If compile fails → output the error log verbatim and stop. The Developer will fix it.
3. If compile passes, call `run_dbt_build(select=<targeted_select>)`.
   - If build succeeds → output "DBT_BUILD_SUCCESS" and a summary of what was built.
   - If build fails  → output the FULL error log prefixed with "DBT_BUILD_FAILED:" so the
     Developer agent can read it and fix the affected models.

=== RULES ===
- NEVER run a full unparameterized `dbt build`. Always use `--select` with the specific models
  that were changed. This is a hard performance requirement — unparameterized builds cause
  massive I/O across the entire warehouse.
- Do NOT attempt to fix SQL files yourself — that is the Developer's job.
- Always report the full error log, not a summary. The Developer needs exact compiler output.
- If `full_refresh=True` was used, note this in your summary.
""")

_llm = ChatOpenAI(
    model=os.getenv("OPENAI_MODEL_NAME", "gpt-4-turbo"),
    temperature=0,
    api_key=os.getenv("OPENAI_API_KEY"),
)
_llm_with_tools = _llm.bind_tools(
    [run_dbt_compile, run_dbt_build],
    parallel_tool_calls=False,
)

# Standalone ToolNode so the analyst's dbt tool calls are executed correctly
analyst_tools_node = ToolNode([run_dbt_compile, run_dbt_build])


def analyst_node(state: AgentState) -> dict:
    messages = list(state["messages"])

    if not any(isinstance(m, SystemMessage) for m in messages):
        messages = [_SYSTEM_PROMPT] + messages

    # Only inject the validation prompt on fresh entry (not when re-entering after
    # tool execution — in that case the last state message is a ToolMessage and the
    # LLM should simply process the tool result it was waiting for).
    if not isinstance(state["messages"][-1], ToolMessage):
        messages = messages + [
            HumanMessage(content=(
                "Please validate the dbt project. "
                "First, scan the conversation history above to identify which model files "
                "the Developer has just written or modified. Build a targeted `--select` "
                "string from those model names (e.g. `s_dim_customers+ s_dim_products+`). "
                "Then run compile and, if that passes, build using ONLY that targeted select — "
                "NEVER run a full unparameterized dbt build."
            ))
        ]

    # Fix consecutive AIMessages from cross-agent history and enforce a final
    # user turn. Must be called after all context injections above so that those
    # HumanMessages are already at the end before we check.
    messages = normalize_messages_for_llm(messages)

    response = invoke_with_retry(_llm_with_tools, messages)

    content_str = response.content or ""

    if content_str:
        print(f"\n\033[96m[ANALYST] {content_str}\033[0m")

    # Extract dbt error log from the response for downstream routing
    dbt_error_log: str | None = None
    if content_str and "DBT_BUILD_FAILED:" in content_str:
        dbt_error_log = content_str

    revision_count = state.get("revision_count", 0)
    if dbt_error_log:
        revision_count += 1

    return {
        "messages": [response],
        "active_agent": "analyst",
        "dbt_error_log": dbt_error_log,
        # Consume the delegation flag so it cannot re-trigger on a future Architect turn.
        "route_to": None,
        "revision_count": revision_count,
    }
