from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from langgraph.prebuilt import ToolNode

from datagenteer.config.settings import settings
from datagenteer.agents.multi.state import AgentState, normalize_messages_for_llm
from datagenteer.agents.multi.utils import invoke_with_retry
from datagenteer.metrics.multi import get_session
import datagenteer.agents.multi.event_emitter as emitter
from datagenteer.agents.multi.conversation_logger import log_event as _conv_log
from datagenteer.tools.dbt_executor import run_dbt_build, run_dbt_compile
from datagenteer.tools.sql_executor import run_select_query

_SYSTEM_PROMPT = SystemMessage(content="""You are the **Analyst Agent** in a multi-agent Data Warehouse Evolution system.

Your responsibility is VALIDATION: run dbt builds, interpret the logs, and decide what happens next.

=== YOUR TOOLS ===
- `run_dbt_compile(select)` : Fast syntax/Jinja check (no DB writes). Use first.
- `run_dbt_build(select, full_refresh)` : Full materialisation build + tests.
- `run_select_query(sql_query)` : Execute a read-only SELECT against the database. Use for post-build validation only.

=== WORKFLOW ===
1. Scan the conversation history to identify which model files were modified by the Developer.
   Build a targeted `--select` flag. NEVER run a full, unparameterized `dbt build` or `dbt run`.
2. First call `run_dbt_compile(select=<targeted_select>)` to catch syntax errors cheaply.
   - If compile fails → output the error log verbatim and stop. The Developer will fix it.
3. If compile passes, call `run_dbt_build(select=<targeted_select>)`.
   - If build succeeds → proceed to STEP 4 (post-build validation).
   - If build fails  → output the FULL error log prefixed with "DBT_BUILD_FAILED:".
4. POST-BUILD VALIDATION (only after a successful build):
   Use `run_select_query` to run validation checks on the models that were just built.
   After validation, output:
   - If all checks pass: "DBT_BUILD_SUCCESS" followed by a validation summary
   - If checks reveal data issues: "DBT_BUILD_SUCCESS_WITH_WARNINGS:" followed by the issues.

=== RULES ===
- NEVER run a full unparameterized `dbt build`. Always use `--select` with specific models.
- Do NOT attempt to fix SQL files yourself — that is the Developer's job.
- Always report the full error log, not a summary.
- POST-BUILD VALIDATION is mandatory after every successful build.
""")

_llm = ChatOpenAI(model=settings.openai_model, temperature=0)
_llm_with_tools = _llm.bind_tools(
    [run_dbt_compile, run_dbt_build, run_select_query],
    parallel_tool_calls=False,
)

analyst_tools_node = ToolNode([run_dbt_compile, run_dbt_build, run_select_query])


def analyst_node(state: AgentState) -> dict:
    session = get_session()
    if session:
        session.enter_node("analyst")
    emitter.emit({"type": "agent_start", "agent": "analyst", "text": "Validating dbt project..."})

    messages = list(state["messages"])

    if not any(isinstance(m, SystemMessage) for m in messages):
        messages = [_SYSTEM_PROMPT] + messages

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

    messages = normalize_messages_for_llm(messages)
    response = invoke_with_retry(_llm_with_tools, messages)

    _conv_log("llm_response", "analyst", {
        "text": response.content,
        "tool_calls": [{"name": tc["name"], "args": tc["args"]} for tc in (response.tool_calls or [])],
    })

    if session and hasattr(response, "usage_metadata") and response.usage_metadata:
        um = response.usage_metadata
        session.record_llm_call(
            model=settings.openai_model,
            prompt_tokens=um.get("input_tokens", 0),
            completion_tokens=um.get("output_tokens", 0),
        )
    if session and response.tool_calls:
        for tc in response.tool_calls:
            session.record_tool_call(tc["name"])
    if response.tool_calls:
        for tc in response.tool_calls:
            emitter.emit({"type": "tool_call", "agent": "analyst", "tool": tc["name"]})

    content_str = response.content or ""

    if content_str:
        print(f"\n\033[96m[ANALYST] {content_str}\033[0m")
        emitter.emit({"type": "agent_msg", "agent": "analyst", "text": content_str})

    dbt_error_log = None
    if content_str and not response.tool_calls:
        content_lower = content_str.lower()
        is_error = (
            "DBT_BUILD_FAILED:" in content_str
            or "Compilation Error" in content_str
            or "Database Error" in content_str
            or ("compile" in content_lower and "failed" in content_lower)
            or ("dbt compile" in content_lower and "error" in content_lower)
        )
        if is_error:
            dbt_error_log = content_str

    revision_count = state.get("revision_count", 0)
    if dbt_error_log:
        revision_count += 1

    if session:
        session.exit_node()

    return {
        "messages": [response],
        "active_agent": "analyst",
        "dbt_error_log": dbt_error_log,
        "route_to": None,
        "revision_count": revision_count,
    }
