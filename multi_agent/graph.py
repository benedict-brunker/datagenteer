"""
graph.py — LangGraph graph assembly for the Multi-Agent DWH Evolution System.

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
    │  │                               │
    │  │                               └─(DBT_BUILD_FAILED, retries < 3)──► developer (repair)
    │  │                                        └─(retries ≥ 3)──► stalemate ──► END
    │  │
    │  └─(route_to="analyst" delegation)──► analyst  (health-check / validate models)
    │                                          │
    │                                          ├─(DBT_BUILD_SUCCESS)──► architect ──► END
    │                                          └─(DBT_BUILD_FAILED)──► developer (repair)
    │
    └─(no tool calls, no pending changes, no delegation)──► END
"""

import os

from langchain_core.messages import AIMessage, ToolMessage, HumanMessage
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import ToolNode

from multi_agent.state import AgentState
from multi_agent.agents.architect import architect_node
from multi_agent.agents.developer import developer_node
from multi_agent.agents.analyst import analyst_node, analyst_tools_node
from multi_agent.tools.db_scanner import get_schema
from multi_agent.tools.sql_executor import execute_sql_batch, run_select_query
from multi_agent.tools.file_editor import list_sql_files, read_sql_file, write_sql_file
from multi_agent.tools.project_context import get_project_context, get_source_config

from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate

# ---------------------------------------------------------------------------
# Shared tool node for Architect's DB + SQL tools
# ---------------------------------------------------------------------------
architect_tools_node = ToolNode([get_schema, get_project_context, get_source_config,
                                  list_sql_files, read_sql_file, run_select_query])


# ---------------------------------------------------------------------------
# QA Review Node
# ---------------------------------------------------------------------------
def qa_review_node(state: AgentState) -> dict:
    COLOR_BLUE = "\033[94m"
    COLOR_GREEN = "\033[92m"
    COLOR_RED = "\033[91m"
    COLOR_RESET = "\033[0m"

    last_msg = state["messages"][-1]
    tool_call = next(tc for tc in last_msg.tool_calls if tc["name"] == "propose_sql_plan")
    proposed_sql = "\n".join(tool_call["args"]["sql_statements"])

    print(f"\n{COLOR_BLUE}[QA_REVIEW] Reviewing SQL plan:{COLOR_RESET}")
    print(f"{COLOR_BLUE}{'-' * 50}\n{proposed_sql}\n{'-' * 50}{COLOR_RESET}")

    # ═══ DETERMINISTIC PRE-CHECK (runs before LLM — catches obvious violations) ═══
    import re as _re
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
            return {
                "messages": [ToolMessage(tool_call_id=tool_call["id"], name="propose_sql_plan", content=f"QA REJECTED: {_msg}")],
                "revision_count": _cnt,
            }

        if _re.search(r'\.(yml|yaml)\b', _sl) or _re.search(r'\bmodels\s*/', _sl):
            _msg = "INVALID: SQL cannot reference file paths. Use <FILE_CHANGES> for file edits."
            print(f"{COLOR_RED}[QA_REVIEW] PRE-CHECK REJECTED: {_msg}{COLOR_RESET}")
            _cnt = state.get("revision_count", 0) + 1
            return {
                "messages": [ToolMessage(tool_call_id=tool_call["id"], name="propose_sql_plan", content=f"QA REJECTED: {_msg}")],
                "revision_count": _cnt,
            }

        if not _valid_sql_starts.match(_s):
            _msg = f"INVALID: Statement does not start with a SQL keyword: '{_s[:50]}'"
            print(f"{COLOR_RED}[QA_REVIEW] PRE-CHECK REJECTED: {_msg}{COLOR_RESET}")
            _cnt = state.get("revision_count", 0) + 1
            return {
                "messages": [ToolMessage(tool_call_id=tool_call["id"], name="propose_sql_plan", content=f"QA REJECTED: {_msg}")],
                "revision_count": _cnt,
            }

    # Pre-check 4: Schema prefix validation (deterministic — replaces unreliable LLM check)
    # All table references in DDL must be schema-qualified (contain a dot separator)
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
                _msg = f"INVALID: Table '{_table_ref}' is missing a schema prefix. Use schema.table format (e.g. agt_ws.dim_customers)."
                print(f"{COLOR_RED}[QA_REVIEW] PRE-CHECK REJECTED: {_msg}{COLOR_RESET}")
                _cnt = state.get("revision_count", 0) + 1
                return {
                    "messages": [
                        ToolMessage(
                            tool_call_id=tool_call["id"],
                            name="propose_sql_plan",
                            content=f"QA REJECTED: {_msg}",
                        )
                    ],
                    "revision_count": _cnt,
                }
    # ═══ All pre-checks passed — proceed to LLM validation ═══
    # Schema prefixes already verified above; LLM only checks Rules 2-4.

    validator_llm = ChatOpenAI(
        model="gpt-4o-mini",
        temperature=0,
        api_key=os.getenv("OPENAI_API_KEY"),
    )

    validation_prompt = ChatPromptTemplate.from_messages([
        ("system", """You are a Senior DBA and Data Warehouse QA Expert for a PostgreSQL environment.

NOTE: Schema prefix validation and SQL keyword checks have already been performed by the
system before this prompt. You do NOT need to re-check them. Every statement that reaches
you has already passed those checks.

CRITICAL RULES (return INVALID if ANY are violated):
0. SQL SYNTAX VALIDATION: The input must be valid SQL. If any statement starts with "dbt"
   or contains non-SQL CLI commands (shell commands, dbt CLI, etc.), return
   "INVALID: CLI commands are not allowed in propose_sql_plan. Use <DELEGATE>analyst</DELEGATE> for dbt tasks."
   SQL must begin with a standard keyword: ALTER, CREATE, INSERT, UPDATE, SELECT, WITH, etc.
1. SCHEMA PREFIXES: Schema prefix validation is handled by the system automatically.
   You do NOT need to check for schema prefixes. If a statement reaches you,
   its schema prefixes have already been verified as correct.
   Focus ONLY on Rules 2, 3, and 4 below.
2. NO DESTRUCTIVE DDL: Reject DROP TABLE, DROP SCHEMA, DROP DATABASE, TRUNCATE.
3. POSTGRESQL DIALECT: Syntax must be 100% valid PostgreSQL.
4. UPDATE after ALTER TABLE to initialize a new column needs no WHERE clause.

OUTPUT FORMAT:
- If all rules are met: output exactly "VALID"
- If any rule is broken: "INVALID: [exact rule broken and how to fix it]"
"""),
        ("human", "{sql}")
    ])

    result = (validation_prompt | validator_llm).invoke({"sql": proposed_sql}).content

    if result.startswith("VALID"):
        print(f"{COLOR_GREEN}[QA_REVIEW] APPROVED.{COLOR_RESET}")
        return {"messages": [], "revision_count": 0}
    else:
        current_count = state.get("revision_count", 0) + 1
        print(f"{COLOR_RED}[QA_REVIEW] REJECTED (attempt {current_count}): {result}{COLOR_RESET}")
        return {
            "messages": [
                ToolMessage(
                    tool_call_id=tool_call["id"],
                    name="propose_sql_plan",
                    content=f"QA REJECTED: {result}",
                )
            ],
            "revision_count": current_count,
        }


# ---------------------------------------------------------------------------
# Human Review Node
# ---------------------------------------------------------------------------
def human_review_node(state: AgentState) -> dict:
    COLOR_YELLOW = "\033[93m"
    COLOR_CYAN = "\033[96m"
    COLOR_RESET = "\033[0m"

    last_msg = state["messages"][-1]
    tool_call = next(tc for tc in last_msg.tool_calls if tc["name"] == "propose_sql_plan")
    sql_statements = tool_call["args"]["sql_statements"]

    print(f"\n{COLOR_YELLOW}{'=' * 50}{COLOR_RESET}")
    print(f"{COLOR_YELLOW}[HUMAN APPROVAL REQUIRED] Unified execution plan:{COLOR_RESET}")
    print(f"{COLOR_YELLOW}{'=' * 50}{COLOR_RESET}")
    for i, sql in enumerate(sql_statements, 1):
        print(f"{COLOR_CYAN}Step {i}:{COLOR_RESET} {sql}")
    print(f"{COLOR_YELLOW}{'-' * 50}{COLOR_RESET}")

    approval = input("Execute this plan? (y/n/feedback): ").strip().lower()
    if approval == "y":
        return {"messages": []}
    return {
        "messages": [
            ToolMessage(
                tool_call_id=tool_call["id"],
                name="propose_sql_plan",
                content=f"HUMAN REJECTED: {approval}",
            )
        ]
    }


# ---------------------------------------------------------------------------
# Execute SQL Node
# ---------------------------------------------------------------------------
def execute_sql_node(state: AgentState) -> dict:
    last_msg = state["messages"][-1]
    tool_call = next(tc for tc in last_msg.tool_calls if tc["name"] == "propose_sql_plan")
    sql_statements = tool_call["args"]["sql_statements"]

    print("\033[92m[EXECUTE_SQL] Executing approved batch…\033[0m")
    result = execute_sql_batch.invoke({"sql_statements": sql_statements})

    return {
        "messages": [
            ToolMessage(
                tool_call_id=tool_call["id"],
                name="propose_sql_plan",
                content=result,
            )
        ]
    }


# ---------------------------------------------------------------------------
# Stalemate Node
# ---------------------------------------------------------------------------
def stalemate_node(state: AgentState) -> dict:
    print("\n\033[91m[STALEMATE] Too many failed attempts — halting loop.\033[0m")
    return {
        "messages": [
            AIMessage(
                content=(
                    "I am stuck after 3 failed attempts. "
                    "Please manually review the SQL / dbt models or refine requirements."
                )
            )
        ]
    }


# ---------------------------------------------------------------------------
# Human File Review Node
# ---------------------------------------------------------------------------
def human_file_review_node(state: AgentState) -> dict:
    import json
    COLOR_YELLOW = "\033[93m"
    COLOR_CYAN = "\033[96m"
    COLOR_RESET = "\033[0m"

    pending = state.get("pending_file_changes") or []
    print(f"\n{COLOR_YELLOW}{'=' * 50}{COLOR_RESET}")
    print(f"{COLOR_YELLOW}[FILE REVIEW REQUIRED] Architect has queued {len(pending)} file change(s):{COLOR_RESET}")
    print(f"{COLOR_YELLOW}{'=' * 50}{COLOR_RESET}")
    for i, change in enumerate(pending, 1):
        path = change.get("path", "unknown")
        content = change.get("content", "")
        preview = content[:300] + ("…" if len(content) > 300 else "")
        print(f"{COLOR_CYAN}Change {i}: {path}{COLOR_RESET}")
        print(preview)
    print(f"{COLOR_YELLOW}{'-' * 50}{COLOR_RESET}")

    approval = input("Apply these file changes? (y/n/feedback): ").strip().lower()
    if approval == "y":
        # Leave pending_file_changes intact — Developer will consume them.
        return {}
    # Human rejected — clear the queue and feed feedback back to Architect.
    return {
        "messages": [
            HumanMessage(content=f"HUMAN REJECTED FILE CHANGES: {approval}. Please revise your plan.")
        ],
        "pending_file_changes": None,
    }


# ---------------------------------------------------------------------------
# Routing functions
# ---------------------------------------------------------------------------

def route_after_architect(state: AgentState) -> str:
    last_msg = state["messages"][-1]
    # 1. Tool calls take highest priority — route to the appropriate tool node.
    #    Meltdown guard: abort if Architect has made >5 consecutive tool calls
    #    (e.g. stuck in a get_schema loop) to prevent infinite cycling.
    if hasattr(last_msg, "tool_calls") and last_msg.tool_calls:
        tool_call_count = 0
        for msg in reversed(state["messages"]):
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                tool_call_count += 1
            else:
                break
        if tool_call_count > 5:
            print("\n\033[91m[SYSTEM] Melt-down guard: Architect stuck in tool-call loop!\033[0m")
            return "stalemate"
        name = last_msg.tool_calls[0]["name"]
        if name == "propose_sql_plan":
            return "qa_review"
        return "architect_tools"  # get_schema or others
    # 2. File changes queued via <FILE_CHANGES> block — MUST go through human
    #    approval before any delegation is evaluated. This prevents the Architect
    #    from bypassing the review gate by mixing <FILE_CHANGES> and <DELEGATE>
    #    in the same turn (the safety guard in architect_node clears route_to, but
    #    this ordering acts as a second line of defence).
    if state.get("pending_file_changes"):
        return "human_file_review"
    # 3. Explicit delegation signal — only reached when no file changes are pending.
    route_to = state.get("route_to")
    if route_to == "analyst":
        return "analyst"
    if route_to == "developer":
        return "developer"
    # 4. Nothing to do — conversation turn is complete.
    return END


def route_after_human_file_review(state: AgentState) -> str:
    # If pending_file_changes still set, human approved — proceed to Developer.
    if state.get("pending_file_changes"):
        return "developer"
    # Human rejected — return to Architect with feedback already in messages.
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
    # 1. Tool calls must be checked FIRST — the analyst may still be mid-execution
    #    even when a stale dbt_error_log from a prior cycle exists in state.
    last = state["messages"][-1]
    if hasattr(last, "tool_calls") and last.tool_calls:
        # Melt-down guard: abort if Analyst has made >5 consecutive tool calls.
        tool_call_count = 0
        for msg in reversed(state["messages"]):
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                tool_call_count += 1
            else:
                break
        if tool_call_count > 5:
            print("\n\033[91m[SYSTEM] Melt-down guard: Analyst stuck in tool-call loop!\033[0m")
            return "stalemate"
        return "analyst_tools"
    # 2. Check for dbt failure signal in the analyst's final response.
    dbt_log = state.get("dbt_error_log")
    if dbt_log and "DBT_BUILD_FAILED" in dbt_log:
        if state.get("revision_count", 0) >= 3:
            return "stalemate"
        return "developer"
    # 3. Build succeeded — return to Architect so it can decide whether follow-up
    #    planning is needed or whether to surface a completion summary to the user.
    #    The Architect's COMPLETION RULE (rule 8) ensures it ends the turn cleanly
    #    when no further action is required, routing the graph to END.
    return "architect"


def route_after_developer(state: AgentState) -> str:
    last = state["messages"][-1]

    # --- Tool-call loop guard for Developer ---
    if hasattr(last, "tool_calls") and last.tool_calls:
        # Count consecutive tool calls in recent messages
        tool_call_count = 0
        for msg in reversed(state["messages"]):
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                tool_call_count += 1
            elif isinstance(msg, HumanMessage) and msg.content == "[acknowledged]":
                continue  # Skip injected acknowledgement messages
            else:
                break  # Non-tool-call message breaks the streak

        # Abort if Developer has made >5 consecutive tool calls (e.g. stuck in read_sql_file loop)
        if tool_call_count > 5:
            print("\n\033[91m[SYSTEM] Melt-down guard: Developer stuck in tool-call loop!\033[0m")
            return "stalemate"

        return "developer_tools"
    # ------------------------------------------

    # Done writing — validate with Analyst
    return "analyst"


# ---------------------------------------------------------------------------
# Graph assembly
# ---------------------------------------------------------------------------
developer_tools_node = ToolNode([list_sql_files, read_sql_file, write_sql_file, get_project_context, get_source_config])


def build_graph():
    builder = StateGraph(AgentState)

    # Nodes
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

    # Edges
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