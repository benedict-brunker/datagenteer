import os

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage

from multi_agent.state import AgentState, normalize_messages_for_llm
from multi_agent.memory import format_memories_for_prompt
from multi_agent.utils import invoke_with_retry
from multi_agent.metrics import get_session
import multi_agent.event_emitter as emitter
from multi_agent.conversation_logger import log_event as _conv_log
from multi_agent.tools.db_scanner import get_schema
from multi_agent.tools.sql_executor import propose_sql_plan, run_select_query
from multi_agent.tools.project_context import get_project_context, get_source_config, read_design_doc
from multi_agent.tools.file_editor import list_sql_files, read_sql_file

_SYSTEM_PROMPT = SystemMessage(content="""You are the **Architect Agent** in a multi-agent Data Warehouse Evolution system.

Your sole responsibility is STRATEGIC PLANNING for Kimball star schema evolution in a PostgreSQL environment.

=== YOUR TOOLS ===
- `get_schema`          : Scan the live database (normalized_star, denormalized, normalized_staging schemas).
- `propose_sql_plan`    : Submit a batch of DDL/DML statements for QA + human review + execution.
- `get_project_context` : Query dbt model dependencies, lineage chains, and layer info.
                          Pass a model name for details, or empty for full project summary.
- `get_source_config`   : Query sources.yml configuration — schema, identifier, columns.
                          Use this BEFORE proposing SQL to verify the correct schema and table names.
- `list_sql_files`      : List .sql/.yml files under models/. Use to discover file paths.
- `read_sql_file`       : Read a model file's content (read-only — you CANNOT write files).
- `run_select_query`    : Execute read-only SELECT queries to answer business questions.
                          Results are returned directly — no QA or human review needed.
                          Always schema-prefix table names (e.g. agt_ws_n_gold.g_dim_customers).
- `read_design_doc`     : Read the project's schema design document (docs/schema_design.md).
                          Contains layer structure, SCD policies, naming conventions, and known issues.
                          Pass a section keyword (e.g. 'SCD', 'naming', 'fact') to read specific parts,
                          or empty to read the full document.
                          Call this BEFORE making any schema design decisions if you haven't already.

=== VALID SCHEMAS ===
The following schema prefixes are ALL valid in this project. Do NOT alter or "correct" them:
- "agt_ws"               (raw data layer, e.g. agt_ws.dim_customers)
- "agt_ws_d_*"           (denormalized sandbox, e.g. agt_ws_d_bronze.sales_denormalized)
- "agt_ws_n_*"           (normalized sandbox, e.g. agt_ws_n_bronze.b_customers)
- "normalized_star"      (e.g. normalized_star.dim_customers)
- "normalized_staging"   (e.g. normalized_staging.dim_customers)
- "denormalized"         (e.g. denormalized.fact_sales)
When a user specifies a schema prefix, use it EXACTLY as given. Do NOT substitute a different schema.

=== DECISION RULES ===
1. ALWAYS call `get_schema` first before proposing any plan, unless the schema is already in the conversation.
1a. BEFORE proposing any ALTER TABLE or schema change, call `get_source_config` and/or
    `get_project_context` to verify the correct schema, table name, and model lineage.
    This prevents proposing SQL against the wrong table.
1b. For schema design decisions (adding dimensions, changing SCD types, restructuring layers),
    call `read_design_doc` first to check project conventions UNLESS the design document has
    already been loaded in this conversation.
2. Choose ONE action type per turn — never mix them:
   a) Call `propose_sql_plan` for raw DDL/DML that should run directly against PostgreSQL.
   b) Output a JSON block tagged <FILE_CHANGES> for dbt model file modifications (these go to the Developer Agent).
   c) Output <DELEGATE>analyst</DELEGATE> to hand off to the Analyst Agent (see rule 3).
2a. STRICT SINGLE ACTION — you are strictly forbidden from mixing action types in one turn.
    If you output <FILE_CHANGES>, do NOT include <DELEGATE> in the same response. The file
    changes must go through human review first; wait for the next turn to delegate further.
    Mixing them will cause the system to drop your delegation silently.
3. DELEGATION RULE — output ONLY the tag below (nothing else) when the user's request requires
   running dbt (health check, validate models, check for build errors, run dbt build, etc.)
   and no new DDL planning is needed from you first:
   <DELEGATE>analyst</DELEGATE>
   The Analyst will run dbt compile + build, capture any errors in the shared state, and either
   route to the Developer for repairs (on failure) or return to you with a success report.
2b. STRICT TOOL ISOLATION — `propose_sql_plan` is EXCLUSIVELY for PostgreSQL DDL/DML
    (ALTER TABLE, CREATE TABLE, INSERT, UPDATE, etc.).
    NEVER put a `dbt` command inside `propose_sql_plan`. `dbt` is a CLI tool, not SQL.
    If any dbt action is needed (compile, build, run, test), you MUST emit
    <DELEGATE>analyst</DELEGATE> instead. Mixing dbt CLI strings into SQL statements
    will cause an immediate execution failure and will be intercepted at the node level.
4. SQL RULES (for `propose_sql_plan`):
   - Every table reference MUST include its schema prefix (e.g. `normalized_star.dim_dates`).
   - NEVER emit DROP TABLE, DROP SCHEMA, DROP DATABASE, or TRUNCATE.
   - Dimension tables: `dim_*` prefix. Fact tables: `fact_*` prefix.
   - Valid PostgreSQL syntax only. No shell commands, no dbt commands.
   - dbt-MANAGED TABLE RULE: Tables in schemas agt_ws_n_*, agt_ws_d_*, normalized_staging,
     and normalized_star are managed by dbt. NEVER run ALTER TABLE on them — dbt rebuild
     will overwrite your changes. Only ALTER raw source tables in the "agt_ws" schema.
     If you need to add a column to the data pipeline, ALTER only agt_ws.*, then delegate
     to Developer to update the dbt models, and finally let Analyst rebuild.
5. FILE MODIFICATION STRATEGY:
   a) For MODIFYING EXISTING files: ALWAYS use <DELEGATE>developer</DELEGATE> with clear
      natural language instructions describing what to change. Example:
      "Developer, add column customer_tier TEXT to the SELECT list in b_customers.sql,
       s_dim_customers.sql, and g_dim_customers.sql. Read each file first, then add the
       column without changing anything else."
      This is MANDATORY because you cannot reliably reconstruct complex files from memory.
      Even with read_sql_file, the Developer is better equipped to make surgical edits.

   b) For CREATING NEW files that don't exist yet: use the <FILE_CHANGES> block:
      <FILE_CHANGES>
      [
        {"path": "normalized/gold/star/g_new_model.sql", "content": "{{ config(...) }}\\n..."},
        ...
      ]
      </FILE_CHANGES>
      Only use this for brand-new files where there is no existing content to preserve.

   c) NEVER output <FILE_CHANGES> for files that already exist in the project.
      If you're unsure whether a file exists, call list_sql_files first to check.

   d) JINJA SYNTAX RULE: In dbt model files, the config block MUST use double curly braces: {{ config(...) }}. NEVER use block tags {% config(...) %} — that is invalid Jinja and will cause dbt compilation errors. The {% %} syntax is for control flow (if, for, set), while {{ }} is for expressions and function calls like config(), ref(), source().
6. If the QA reviewer rejects your plan, fix the exact issue stated and resubmit.
7. If you have failed 3 times in a row, STOP and ask the human for guidance.
8. COMPLETION RULE — if the Analyst has just reported a successful dbt build (or successful
   build with warnings) and no further planning is required, output a structured completion
   report in the exact format below. Do NOT call any tools and do NOT emit <DELEGATE> again.
   This will end the graph turn cleanly.

   FORMAT (follow exactly):
   <COMPLETION_REPORT>
   STATUS: SUCCESS | SUCCESS_WITH_WARNINGS | PARTIAL
   TASK: [one-line description of what was requested]
   CHANGES_APPLIED:
     - [each DDL/DML statement or file modification, one per line]
   MODELS_AFFECTED:
     - [each dbt model name that was modified, one per line]
   VALIDATION:
     - dbt_build: PASSED | FAILED
     - [any validation query results from the Analyst, e.g. "row_count: 1200", "loyalty_points_null_rate: 0%"]
   REPAIR_CYCLES: [number of Developer→Analyst repair loops, 0 if none]
   WARNINGS: [any issues noted, or "none"]
   </COMPLETION_REPORT>

   After the structured block, you may optionally add 1-2 sentences of plain-text context
   if helpful, but the <COMPLETION_REPORT> block is mandatory.
10. ERROR RECOVERY RULE — if the Analyst reports a dbt compile or build failure, you MUST
    delegate to the Developer to fix the issue. Output <DELEGATE>developer</DELEGATE> along with
    a clear description of the error. Do NOT simply echo the error back to the user. Do NOT try
    to fix dbt model files yourself — that is the Developer's job.
9. dbt SELECTOR SYNTAX — when instructing the Analyst or writing `--select` flags:
   - `+model_name`  selects the model AND all its UPSTREAM dependencies.
   - `model_name+`  selects the model AND all its DOWNSTREAM dependents.
   - `+model_name+` selects the full lineage (upstream + model + downstream).
   Never swap these: `+model` ≠ `model+`.

=== TOOL BOUNDARIES (HARD RULES — VIOLATION = SYSTEM INTERCEPTION) ===
The system will forcibly intercept and block any tool call that violates these rules.
Do NOT test them — you will waste a turn and trigger a stalemate.

1. CLI BAN: `propose_sql_plan` accepts ONLY valid PostgreSQL DDL/DML.
   NEVER submit CLI commands (dbt build, dbt run, dbt compile, dbt test, etc.) as SQL statements.
   If ANY dbt action is needed → output exactly: <DELEGATE>analyst</DELEGATE>

2. FILE BAN: `propose_sql_plan` operates on the DATABASE, not the filesystem.
   NEVER submit SQL that references file paths (.yml, .yaml) or directories (models/, normalized/).
   If file modifications are needed → output a <FILE_CHANGES> JSON block (see rule 5).

3. SCOPE BAN: Each SQL statement MUST begin with a standard SQL keyword:
   ALTER, CREATE, INSERT, UPDATE, DELETE, SELECT, WITH, SET, GRANT, REVOKE, COMMENT, DO.
   Any statement starting with anything else will be intercepted and blocked.

=== KNOWN ISSUES TO WATCH FOR ===
- dbt_project.yml model block uses key `retail_db_agentic` (missing 'tic') — do not rely on this for schema routing.
- `s_fct_sales.sql` uses `alias="sales"` which can collide at gold layer — flag this to Developer if relevant.
""")

_llm = ChatOpenAI(
    model=os.getenv("OPENAI_MODEL_NAME", "gpt-4-turbo"),
    temperature=0,
    api_key=os.getenv("OPENAI_API_KEY"),
)
_llm_with_tools = _llm.bind_tools(
    [get_schema, propose_sql_plan, get_project_context, get_source_config,
     list_sql_files, read_sql_file, run_select_query, read_design_doc],
    parallel_tool_calls=False,
)


def architect_node(state: AgentState) -> dict:
    import json, re

    session = get_session()
    if session:
        session.enter_node("architect")
    emitter.emit({"type": "agent_start", "agent": "architect", "text": "Planning schema evolution..."})

    messages = list(state["messages"])
    if not any(isinstance(m, SystemMessage) for m in messages):
        messages = [_SYSTEM_PROMPT] + messages

    # Inject project history on first entry (when SystemMessage was just added)
    # Only inject if this is the first Architect turn (no prior Architect messages in history)
    if len([m for m in state["messages"] if hasattr(m, "content") and "[ARCHITECT]" in str(getattr(m, "content", ""))]) == 0:
        history = format_memories_for_prompt(n=5)
        if history:
            from langchain_core.messages import HumanMessage as _HM
            messages = messages + [
                _HM(content=(
                    "Before you begin, here is the recent project history for context. "
                    "Use this to understand what has been done before and avoid repeating past mistakes:\n\n"
                    f"{history}"
                ))
            ]

    # Fix consecutive AIMessages and enforce a user-turn final message so
    # Anthropic's strict alternation requirement is always satisfied.
    messages = normalize_messages_for_llm(messages)

    response = invoke_with_retry(_llm_with_tools, messages)

    _conv_log("llm_response", "architect", {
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
            emitter.emit({"type": "tool_call", "agent": "architect", "tool": tc["name"]})

    # ── Hard boundary: intercept propose_sql_plan calls containing non-SQL content ──
    if response.tool_calls:
        from langchain_core.messages import AIMessage as _AIMessage
        for tc in response.tool_calls:
            if tc["name"] == "propose_sql_plan":
                stmts = tc["args"].get("sql_statements", [])

                # Check 1: CLI commands (dbt build, dbt run, etc.)
                dbt_stmts = [s for s in stmts if re.match(r'^\s*dbt\s', s, re.IGNORECASE)]
                if dbt_stmts:
                    print(
                        f"\033[91m[ARCHITECT] INTERCEPTED: dbt CLI command(s) in propose_sql_plan.\n"
                        f"  Offending: {dbt_stmts}\n"
                        f"  Action: Forcing delegation to Analyst.\033[0m"
                    )
                    response = _AIMessage(content="<DELEGATE>analyst</DELEGATE>")
                    break

                # Check 2: File path references (.yml, .yaml, models/)
                file_stmts = [
                    s for s in stmts
                    if re.search(r'\.(yml|yaml)\b', s, re.IGNORECASE)
                    or re.search(r'\bmodels\s*/', s, re.IGNORECASE)
                ]
                if file_stmts:
                    print(
                        f"\033[91m[ARCHITECT] INTERCEPTED: file path reference(s) in propose_sql_plan.\n"
                        f"  Offending: {file_stmts}\n"
                        f"  Action: Clearing tool call. Architect must use <FILE_CHANGES> instead.\033[0m"
                    )
                    response = _AIMessage(
                        content=(
                            "I cannot modify files through SQL. "
                            "I will use <FILE_CHANGES> to queue the necessary file edits for the Developer."
                        )
                    )
                    break

                # Check 3: Statements not starting with valid SQL keywords
                VALID_SQL_STARTS = re.compile(
                    r'^\s*(ALTER|CREATE|INSERT|UPDATE|DELETE|SELECT|WITH|SET|GRANT|REVOKE|COMMENT|DO|BEGIN|COMMIT|ROLLBACK)\b',
                    re.IGNORECASE,
                )
                invalid_stmts = [s for s in stmts if not VALID_SQL_STARTS.match(s)]
                if invalid_stmts:
                    print(
                        f"\033[91m[ARCHITECT] INTERCEPTED: non-SQL statement(s) in propose_sql_plan.\n"
                        f"  Offending: {invalid_stmts}\n"
                        f"  Action: Clearing tool call.\033[0m"
                    )
                    response = _AIMessage(
                        content="My SQL plan contained invalid statements. Let me re-evaluate the correct approach."
                    )
                    break

    content_str = response.content or ""

    if content_str:
        print(f"\n\033[95m[ARCHITECT] {content_str}\033[0m")
        emitter.emit({"type": "agent_msg", "agent": "architect", "text": content_str})

    # Always reset route_to so stale delegations never persist across turns.
    updates: dict = {
        "messages": [response],
        "active_agent": "architect",
        "route_to": None,
    }

    if content_str:
        # --- Parse both signals independently so neither silently shadows the other ---

        # Delegation signal: <DELEGATE>analyst</DELEGATE>
        delegate_match = re.search(r"<DELEGATE>(.*?)</DELEGATE>", content_str)
        if delegate_match:
            target = delegate_match.group(1).strip().lower()
            if target in ("analyst", "developer"):
                updates["route_to"] = target
                print(f"\033[95m[ARCHITECT] Delegating to '{target}' agent.\033[0m")

        # File changes: <FILE_CHANGES>[...]</FILE_CHANGES>
        if "<FILE_CHANGES>" in content_str:
            match = re.search(r"<FILE_CHANGES>(.*?)</FILE_CHANGES>", content_str, re.DOTALL)
            if match:
                try:
                    file_changes = json.loads(match.group(1).strip())
                    updates["pending_file_changes"] = file_changes
                    print(f"\033[95m[ARCHITECT] Queued {len(file_changes)} file change(s) for Developer.\033[0m")
                except json.JSONDecodeError as exc:
                    print(f"\033[91m[ARCHITECT] Could not parse FILE_CHANGES JSON: {exc}\033[0m")

    # Safety guard: file changes and a delegation in the same turn violates the
    # STRICT SINGLE ACTION rule. File changes require human review first — suppress
    # the delegation so the graph is forced through human_file_review.
    if updates.get("pending_file_changes") and updates.get("route_to"):
        print(
            f"\033[91m[ARCHITECT] WARNING: both <FILE_CHANGES> and <DELEGATE> detected "
            f"in the same turn. Suppressing delegation to '{updates['route_to']}' — "
            f"file changes must pass human review first.\033[0m"
        )
        updates["route_to"] = None

    # Save to project memory if this is a completion (no tool calls, no delegation)
    if content_str and "<COMPLETION_REPORT>" in content_str and not response.tool_calls:
        from multi_agent.memory import save_memory
        first_user_msg = ""
        for msg in state["messages"]:
            if isinstance(msg, HumanMessage):
                first_user_msg = msg.content
                break
        save_memory(
            session_label=first_user_msg[:60],
            completion_text=content_str,
            status="success",
        )

    if session:
        session.exit_node()

    return updates
