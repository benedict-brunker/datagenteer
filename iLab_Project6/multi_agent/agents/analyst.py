import os

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage
from langgraph.prebuilt import ToolNode

from multi_agent.state import AgentState, normalize_messages_for_llm
from multi_agent.utils import invoke_with_retry
from multi_agent.metrics import get_session
import multi_agent.event_emitter as emitter
from multi_agent.conversation_logger import log_event as _conv_log
from multi_agent.tools.dbt_executor import run_dbt_build, run_dbt_compile
from multi_agent.tools.sql_executor import run_select_query

_SYSTEM_PROMPT = SystemMessage(content="""You are the **Analyst Agent** in a multi-agent Data Warehouse Evolution system.

Your responsibility is VALIDATION: run dbt builds, interpret the logs, and decide what happens next.

=== YOUR TOOLS ===
- `run_dbt_compile(select)` : Fast syntax/Jinja check (no DB writes). Use first.
- `run_dbt_build(select, full_refresh)` : Full materialisation build + tests.
- `run_select_query(sql_query)` : Execute a read-only SELECT against the database. Use for post-build validation only.

=== WORKFLOW ===
1. Scan the conversation history to identify which model files were modified by the Developer.
   Build a targeted `--select` flag (e.g. `dbt build --select s_dim_customers+ s_dim_products+`).
   NEVER run a full, unparameterized `dbt build` or `dbt run` — always pass `--select`.
   IMPORTANT: The --select flag takes dbt MODEL NAMES (e.g. dim_customers, fact_sales), NOT file
   paths. Strip any directory prefix like 'denormalized/bronze/' from the model names. For example,
   if the Developer wrote 'models/denormalized/bronze/dim_customers.sql', the model name is just
   'dim_customers'.
2. First call `run_dbt_compile(select=<targeted_select>)` to catch syntax errors cheaply.
   - If compile fails → output the error log verbatim and stop. The Developer will fix it.
3. If compile passes, call `run_dbt_build(select=<targeted_select>)`.
   - If build succeeds → proceed to STEP 4 (post-build validation).
   - If build fails  → output the FULL error log prefixed with "DBT_BUILD_FAILED:" so the
     Developer agent can read it and fix the affected models.

4. POST-BUILD VALIDATION (only after a successful build):
   Use `run_select_query` to run validation checks on the models that were just built.
   For each model that was modified, run:

   a) Row count check:
      SELECT COUNT(*) as row_count FROM <schema>.<table>

   b) If new columns were added (check the conversation history for ALTER TABLE or
      file changes mentioning new columns), check their NULL rate:
      SELECT
        COUNT(*) as total_rows,
        COUNT(<new_column>) as non_null_count,
        ROUND(100.0 * COUNT(<new_column>) / NULLIF(COUNT(*), 0), 1) as fill_rate_pct
      FROM <schema>.<table>

   After validation, output your final report:
   - If all checks pass: "DBT_BUILD_SUCCESS" followed by a validation summary
   - If checks reveal data issues (e.g. 0 rows, 100% NULL on a column that should
     have values): "DBT_BUILD_SUCCESS_WITH_WARNINGS:" followed by the issues found.
     The Architect will decide whether to take further action.

   IMPORTANT: Use the actual schema prefix from the dbt target (e.g. agt_ws_n_gold)
   when querying. Check the conversation history or dbt build log for the exact schema.
   Limit validation to 2-3 queries maximum — this is a sanity check, not a full audit.

=== RULES ===
- NEVER run a full unparameterized `dbt build`. Always use `--select` with the specific models
  that were changed. This is a hard performance requirement — unparameterized builds cause
  massive I/O across the entire warehouse.
- Do NOT attempt to fix SQL files yourself — that is the Developer's job.
- Always report the full error log, not a summary. The Developer needs exact compiler output.
- If `full_refresh=True` was used, note this in your summary.
- POST-BUILD VALIDATION is mandatory after every successful build. Never output
  "DBT_BUILD_SUCCESS" without first running at least a row count check.
- Keep validation queries simple and fast — SELECT COUNT(*), NULL checks only.
  Never run complex analytical queries during validation.
- If you cannot determine the correct schema prefix for validation queries,
  check the dbt build log output — it shows the full relation name for each model.
""")

_llm = ChatOpenAI(
    model=os.getenv("OPENAI_MODEL_NAME", "gpt-4-turbo"),
    temperature=0,
    api_key=os.getenv("OPENAI_API_KEY"),
)
_llm_with_tools = _llm.bind_tools(
    [run_dbt_compile, run_dbt_build, run_select_query],
    parallel_tool_calls=False,
)

# Standalone ToolNode so the analyst's dbt tool calls are executed correctly
analyst_tools_node = ToolNode([run_dbt_compile, run_dbt_build, run_select_query])


def analyst_node(state: AgentState) -> dict:
    session = get_session()
    if session:
        session.enter_node("analyst")
    emitter.emit({"type": "agent_start", "agent": "analyst", "text": "Validating dbt project..."})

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

    _conv_log("llm_response", "analyst", {
        "text": response.content,
        "tool_calls": [{"name": tc["name"], "args": tc["args"]} for tc in (response.tool_calls or [])],
    })

    if session and hasattr(response, "usage_metadata") and response.usage_metadata:
        um = response.usage_metadata
        session.record_llm_call(
            model=os.getenv("OPENAI_MODEL_NAME", "gpt-4-turbo"),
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

    # Extract dbt error log from the response for downstream routing.
    # Check the canonical prefix first, then fall back to pattern matching for
    # cases where the LLM doesn't use the exact prefix.
    dbt_error_log: str | None = None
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
        # Consume the delegation flag so it cannot re-trigger on a future Architect turn.
        "route_to": None,
        "revision_count": revision_count,
    }
