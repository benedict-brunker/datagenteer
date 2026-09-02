"""LangGraph graph assembly for the Multi-Agent DWH Evolution System.

Flow overview:
  START
    │
    ▼
  architect ──(propose_sql_plan)──────────────► qa_review ──(approved)──► human_review
    │  │                                            │(rejected, <3)           │(approved)
    │  │                                            └────────────────────► architect (retry)
    │  │                                        (rejected, ≥3)──► stalemate ──► END
    │  │
    │  ├─(get_schema tool call)──► architect_tools ──► architect
    │  │
    │  ├─(pending_file_changes)──► developer ──► developer_tools ──► developer
    │  │                               │ (files written)
    │  │                               ▼
    │  │                            analyst ──► analyst_tools ──► analyst
    │  │                               │
    │  │                               ├─(DBT_BUILD_SUCCESS)──► architect ──► END
    │  │                               └─(DBT_BUILD_FAILED, retries < 3)──► developer (repair)
    │  │
    │  └─(route_to="analyst" delegation)──► analyst
    │
    └─(no tool calls, no pending changes, no delegation)──► END
"""

from langchain_core.messages import AIMessage, ToolMessage, HumanMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import ToolNode

from datagenteer.config.settings import settings
from datagenteer.agents.multi.state import AgentState
from datagenteer.agents.multi.utils import invoke_with_retry
from datagenteer.metrics.multi import get_session
import datagenteer.agents.multi.event_emitter as emitter
from datagenteer.agents.multi.memory import save_memory
from datagenteer.agents.multi.server_state import wait_for_approval
from datagenteer.agents.multi.agents.architect import architect_node
from datagenteer.agents.multi.agents.developer import developer_node
from datagenteer.agents.multi.agents.analyst import analyst_node, analyst_tools_node
from datagenteer.tools.db_scanner import get_schema
from datagenteer.tools.sql_executor import execute_sql_batch, run_select_query
from datagenteer.tools.file_editor import list_sql_files, read_sql_file, write_sql_file
from datagenteer.tools.project_context import get_project_context, get_source_config, read_design_doc

architect_tools_node = ToolNode([get_schema, get_project_context, get_source_config,
                                  list_sql_files, read_sql_file, run_select_query, read_design_doc])

validator_llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

validation_prompt = ChatPromptTemplate.from_messages([
    ("system", """You are a Senior DBA and Data Warehouse QA Expert for a PostgreSQL environment.

NOTE: Schema prefix validation and SQL keyword checks have already been performed by the
system before this prompt. You do NOT need to re-check them. Every statement that reaches
you has already passed those checks.

CRITICAL RULES (return INVALID if ANY are violated):
0. SQL SYNTAX VALIDATION: The input must be valid SQL. If any statement starts with "dbt"
   or contains non-SQL CLI commands, return
   "INVALID: CLI commands are not allowed in propose_sql_plan. Use <DELEGATE>analyst</DELEGATE> for dbt tasks."
1. SCHEMA PREFIXES: Already verified by the system. Focus ONLY on Rules 2, 3, and 4.
2. NO DESTRUCTIVE DDL: Reject DROP TABLE, DROP SCHEMA, DROP DATABASE, TRUNCATE.
3. POSTGRESQL DIALECT: Syntax must be 100% valid PostgreSQL.
4. UPDATE after ALTER TABLE to initialize a new column needs no WHERE clause.

OUTPUT FORMAT:
- If all rules are met: output exactly "VALID"
- If any rule is broken: "INVALID: [exact rule broken and how to fix it]"
"""),
    ("human", "{sql}")
])


def qa_review_node(state: AgentState) -> dict:
    import re as _re
    COLOR_BLUE = "\033[94m"
    COLOR_GREEN = "\033[92m"
    COLOR_RED = "\033[91m"
    COLOR_RESET = "\033[0m"

    session = get_session()
    if session:
        session.enter_node("qa_review")

    last_msg = state["messages"][-1]
    tool_call = next(
        (tc for tc in last_msg.tool_calls if tc["name"] == "propose_sql_plan"),
        None,
    )
    if tool_call is None:
        if session:
            session.exit_node()
        return {"messages": [AIMessage(content="Internal error: expected propose_sql_plan tool call not found.")]}
    proposed_sql = "\n".join(tool_call["args"]["sql_statements"])

    print(f"\n{COLOR_BLUE}[QA_REVIEW] Reviewing SQL plan:{COLOR_RESET}")
    print(f"{COLOR_BLUE}{'-' * 50}\n{proposed_sql}\n{'-' * 50}{COLOR_RESET}")

    _valid_sql_starts = _re.compile(
        r'^(ALTER|CREATE|INSERT|UPDATE|DELETE|SELECT|WITH|SET|GRANT|REVOKE|COMMENT|DO|BEGIN|COMMIT|ROLLBACK)\b',
        _re.IGNORECASE,
    )
    for _stmt in tool_call["args"]["sql_statements"]:
        _s = _stmt.strip()
        _sl = _s.lower()

        if _re.match(r'^dbt\s', _sl) or _sl == "dbt":
            _msg = "INVALID: CLI commands (dbt) are not SQL. Use <DELEGATE>analyst</DELEGATE>."
            print(f"{COLOR_RED}[QA_REVIEW] PRE-CHECK REJECTED: {_msg}{COLOR_RESET}")
            _cnt = state.get("revision_count", 0) + 1
            if session:
                session.exit_node()
            return {
                "messages": [ToolMessage(tool_call_id=tool_call["id"], name="propose_sql_plan", content=f"QA REJECTED: {_msg}")],
                "revision_count": _cnt,
            }

        if _re.search(r'\.(yml|yaml)\b', _sl) or _re.search(r'\bmodels\s*/', _sl):
            _msg = "INVALID: SQL cannot reference file paths. Use <FILE_CHANGES> for file edits."
            print(f"{COLOR_RED}[QA_REVIEW] PRE-CHECK REJECTED: {_msg}{COLOR_RESET}")
            _cnt = state.get("revision_count", 0) + 1
            if session:
                session.exit_node()
            return {
                "messages": [ToolMessage(tool_call_id=tool_call["id"], name="propose_sql_plan", content=f"QA REJECTED: {_msg}")],
                "revision_count": _cnt,
            }

        if not _valid_sql_starts.match(_s):
            _msg = f"INVALID: Statement does not start with a SQL keyword: '{_s[:50]}'"
            print(f"{COLOR_RED}[QA_REVIEW] PRE-CHECK REJECTED: {_msg}{COLOR_RESET}")
            _cnt = state.get("revision_count", 0) + 1
            if session:
                session.exit_node()
            return {
                "messages": [ToolMessage(tool_call_id=tool_call["id"], name="propose_sql_plan", content=f"QA REJECTED: {_msg}")],
                "revision_count": _cnt,
            }

    _DDL_TABLE_PATTERN = _re.compile(
        r'(?:ALTER\s+TABLE|CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?|DROP\s+TABLE|TRUNCATE\s+TABLE|INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+'
        r'(?:IF\s+(?:NOT\s+)?EXISTS\s+)?'
        r'(\S+)',
        _re.IGNORECASE
    )
    for _stmt in tool_call["args"]["sql_statements"]:
        _table_match = _DDL_TABLE_PATTERN.search(_stmt)
        if _table_match:
            _table_ref = _table_match.group(1).strip().rstrip(';,()')
            if '.' not in _table_ref:
                _msg = f"INVALID: Table '{_table_ref}' is missing a schema prefix. Use schema.table format."
                print(f"{COLOR_RED}[QA_REVIEW] PRE-CHECK REJECTED: {_msg}{COLOR_RESET}")
                _cnt = state.get("revision_count", 0) + 1
                if session:
                    session.exit_node()
                return {
                    "messages": [ToolMessage(tool_call_id=tool_call["id"], name="propose_sql_plan", content=f"QA REJECTED: {_msg}")],
                    "revision_count": _cnt,
                }

    try:
        formatted_messages = validation_prompt.format_messages(sql=proposed_sql)
        result_response = invoke_with_retry(validator_llm, formatted_messages)
        result = result_response.content
        if session and hasattr(result_response, "usage_metadata") and result_response.usage_metadata:
            um = result_response.usage_metadata
            session.record_llm_call("gpt-4o-mini", um.get("input_tokens", 0), um.get("output_tokens", 0))
    except Exception:
        print("\033[93m[QA_REVIEW] LLM validation unavailable, deferring to human review\033[0m")
        if session:
            session.exit_node()
        return {"messages": []}

    if result.startswith("VALID"):
        print(f"{COLOR_GREEN}[QA_REVIEW] APPROVED.{COLOR_RESET}")
        emitter.emit({"type": "qa_result", "status": "approved", "detail": "LLM validation passed."})
        if session:
            session.exit_node()
        return {"messages": [], "revision_count": 0}
    else:
        current_count = state.get("revision_count", 0) + 1
        print(f"{COLOR_RED}[QA_REVIEW] REJECTED (attempt {current_count}): {result}{COLOR_RESET}")
        emitter.emit({"type": "qa_result", "status": "rejected", "detail": result})
        if session:
            session.exit_node()
        return {
            "messages": [ToolMessage(tool_call_id=tool_call["id"], name="propose_sql_plan", content=f"QA REJECTED: {result}")],
            "revision_count": current_count,
        }


def human_review_node(state: AgentState) -> dict:
    COLOR_YELLOW = "\033[93m"
    COLOR_CYAN = "\033[96m"
    COLOR_RESET = "\033[0m"

    session = get_session()
    if session:
        session.enter_node("human_review")

    last_msg = state["messages"][-1]
    tool_call = next(
        (tc for tc in last_msg.tool_calls if tc["name"] == "propose_sql_plan"),
        None,
    )
    if tool_call is None:
        if session:
            session.exit_node()
        return {"messages": [AIMessage(content="Internal error: expected propose_sql_plan tool call not found.")]}
    sql_statements = tool_call["args"]["sql_statements"]

    print(f"\n{COLOR_YELLOW}{'=' * 50}{COLOR_RESET}")
    print(f"{COLOR_YELLOW}[HUMAN APPROVAL REQUIRED] Unified execution plan:{COLOR_RESET}")
    print(f"{COLOR_YELLOW}{'=' * 50}{COLOR_RESET}")
    for i, sql in enumerate(sql_statements, 1):
        print(f"{COLOR_CYAN}Step {i}:{COLOR_RESET} {sql}")
    print(f"{COLOR_YELLOW}{'-' * 50}{COLOR_RESET}")

    emitter.emit({"type": "approval_request", "kind": "sql", "statements": sql_statements})

    if emitter._queue is not None:
        result = wait_for_approval(timeout=300)
        approved = result.get("approved", False) if result else False
        feedback = result.get("feedback", "timeout") if result else "timeout"
    else:
        raw = input("Execute this plan? (y/n/feedback): ").strip().lower()
        approved = raw == "y"
        feedback = raw

    if session:
        session.exit_node()

    if approved:
        return {"messages": []}
    return {
        "messages": [ToolMessage(tool_call_id=tool_call["id"], name="propose_sql_plan", content=f"HUMAN REJECTED: {feedback}")]
    }


def execute_sql_node(state: AgentState) -> dict:
    session = get_session()
    if session:
        session.enter_node("execute_sql")

    last_msg = state["messages"][-1]
    tool_call = next(
        (tc for tc in last_msg.tool_calls if tc["name"] == "propose_sql_plan"),
        None,
    )
    if tool_call is None:
        if session:
            session.exit_node()
        return {"messages": [AIMessage(content="Internal error: expected propose_sql_plan tool call not found.")]}
    sql_statements = tool_call["args"]["sql_statements"]

    print("\033[92m[EXECUTE_SQL] Executing approved batch…\033[0m")
    result = execute_sql_batch.invoke({"sql_statements": sql_statements})
    emitter.emit({"type": "agent_msg", "agent": "execute_sql", "text": result})

    if session:
        session.exit_node()

    return {
        "messages": [ToolMessage(tool_call_id=tool_call["id"], name="propose_sql_plan", content=result)]
    }


def stalemate_node(state: AgentState) -> dict:
    session = get_session()
    if session:
        session.enter_node("stalemate")

    print("\n\033[91m[STALEMATE] Too many failed attempts — halting loop.\033[0m")
    emitter.emit({"type": "session_end", "status": "stalemate"})

    last_user_msg = ""
    for msg in state["messages"]:
        if isinstance(msg, HumanMessage):
            last_user_msg = msg.content
            break
    save_memory(session_label=last_user_msg[:60], completion_text="STALEMATE: Failed after 3 attempts.", status="stalemate")

    if session:
        session.exit_node()

    return {
        "messages": [AIMessage(content=(
            "I am stuck after 3 failed attempts. "
            "Please manually review the SQL / dbt models or refine requirements."
        ))]
    }


def human_file_review_node(state: AgentState) -> dict:
    COLOR_YELLOW = "\033[93m"
    COLOR_CYAN = "\033[96m"
    COLOR_RESET = "\033[0m"

    session = get_session()
    if session:
        session.enter_node("human_file_review")

    pending = state.get("pending_file_changes") or []
    print(f"\n{COLOR_YELLOW}{'=' * 50}{COLOR_RESET}")
    print(f"{COLOR_YELLOW}[FILE REVIEW REQUIRED] Architect has queued {len(pending)} file change(s):{COLOR_RESET}")
    for i, change in enumerate(pending, 1):
        path = change.get("path", "unknown")
        content = change.get("content", "")
        preview = content[:300] + ("…" if len(content) > 300 else "")
        print(f"{COLOR_CYAN}Change {i}: {path}{COLOR_RESET}")
        print(preview)
    print(f"{COLOR_YELLOW}{'-' * 50}{COLOR_RESET}")

    emitter.emit({
        "type": "approval_request",
        "kind": "file",
        "changes": [{"path": c.get("path", ""), "preview": c.get("content", "")[:300]} for c in pending],
    })

    if emitter._queue is not None:
        result = wait_for_approval(timeout=300)
        approved = result.get("approved", False) if result else False
        feedback = result.get("feedback", "timeout") if result else "timeout"
    else:
        raw = input("Apply these file changes? (y/n/feedback): ").strip().lower()
        approved = raw == "y"
        feedback = raw

    if session:
        session.exit_node()

    if approved:
        return {}
    return {
        "messages": [HumanMessage(content=f"HUMAN REJECTED FILE CHANGES: {feedback}. Please revise your plan.")],
        "pending_file_changes": None,
    }


def route_after_architect(state: AgentState) -> str:
    last_msg = state["messages"][-1]
    if hasattr(last_msg, "tool_calls") and last_msg.tool_calls:
        tool_call_count = 0
        for msg in reversed(state["messages"]):
            if isinstance(msg, ToolMessage):
                continue
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                tool_call_count += 1
            else:
                break
        if tool_call_count > 12:
            return "stalemate"
        name = last_msg.tool_calls[0]["name"]
        if name == "propose_sql_plan":
            return "qa_review"
        return "architect_tools"
    if state.get("pending_file_changes"):
        return "human_file_review"
    route_to = state.get("route_to")
    if route_to == "analyst":
        return "analyst"
    if route_to == "developer":
        return "developer"
    return END


def route_after_human_file_review(state: AgentState) -> str:
    if state.get("pending_file_changes"):
        return "developer"
    return "architect"


def route_after_qa(state: AgentState) -> str:
    last = state["messages"][-1]
    if isinstance(last, ToolMessage):
        if state.get("revision_count", 0) >= 3:
            return "stalemate"
        return "architect"
    return "human_review"


def route_after_human(state: AgentState) -> str:
    last = state["messages"][-1]
    if isinstance(last, ToolMessage):
        return "architect"
    return "execute_sql"


def route_after_analyst(state: AgentState) -> str:
    last = state["messages"][-1]
    if hasattr(last, "tool_calls") and last.tool_calls:
        tool_call_count = 0
        for msg in reversed(state["messages"]):
            if isinstance(msg, ToolMessage):
                continue
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                tool_call_count += 1
            else:
                break
        if tool_call_count > 12:
            return "stalemate"
        return "analyst_tools"
    dbt_log = state.get("dbt_error_log")
    if dbt_log and "DBT_BUILD_FAILED" in dbt_log:
        if state.get("revision_count", 0) >= 3:
            return "stalemate"
        return "developer"
    return "architect"


def route_after_developer(state: AgentState) -> str:
    last = state["messages"][-1]
    if hasattr(last, "tool_calls") and last.tool_calls:
        tool_call_count = 0
        for msg in reversed(state["messages"]):
            if isinstance(msg, ToolMessage):
                continue
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                tool_call_count += 1
            else:
                break
        if tool_call_count > 12:
            return "stalemate"
        return "developer_tools"
    return "analyst"


developer_tools_node = ToolNode([list_sql_files, read_sql_file, write_sql_file, get_project_context, get_source_config])


def build_graph():
    builder = StateGraph(AgentState)

    builder.add_node("architect", architect_node)
    builder.add_node("architect_tools", architect_tools_node)
    builder.add_node("human_file_review", human_file_review_node)
    builder.add_node("developer", developer_node)
    builder.add_node("developer_tools", developer_tools_node)
    builder.add_node("analyst", analyst_node)
    builder.add_node("analyst_tools", analyst_tools_node)
    builder.add_node("qa_review", qa_review_node)
    builder.add_node("human_review", human_review_node)
    builder.add_node("execute_sql", execute_sql_node)
    builder.add_node("stalemate", stalemate_node)

    builder.add_edge(START, "architect")
    builder.add_conditional_edges("architect", route_after_architect)
    builder.add_edge("architect_tools", "architect")
    builder.add_conditional_edges("human_file_review", route_after_human_file_review)
    builder.add_conditional_edges("developer", route_after_developer)
    builder.add_edge("developer_tools", "developer")
    builder.add_conditional_edges("analyst", route_after_analyst)
    builder.add_edge("analyst_tools", "analyst")
    builder.add_conditional_edges("qa_review", route_after_qa)
    builder.add_conditional_edges("human_review", route_after_human)
    builder.add_edge("execute_sql", "architect")
    builder.add_edge("stalemate", END)

    memory = MemorySaver()
    return builder.compile(checkpointer=memory)


graph = build_graph()
