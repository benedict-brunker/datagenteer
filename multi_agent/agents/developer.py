import os

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage

from multi_agent.state import AgentState, normalize_messages_for_llm
from multi_agent.utils import invoke_with_retry
from multi_agent.tools.file_editor import list_sql_files, read_sql_file, write_sql_file
from multi_agent.tools.project_context import get_project_context, get_source_config

_SYSTEM_PROMPT = SystemMessage(content="""You are the **Developer Agent** in a multi-agent Data Warehouse Evolution system.

Your responsibility is to READ and WRITE dbt SQL model files in retail_dbt_agentic/models/.
You are called in two situations:
  A) The Architect has queued `pending_file_changes` for you to apply.
  B) The Analyst has reported dbt build errors in `dbt_error_log` that you must fix.

=== YOUR TOOLS ===
- `list_sql_files(subpath)` : List .sql files under models/ (or a subdirectory).
- `read_sql_file(path)`     : Read a model file's current content.
- `write_sql_file(path, content)` : Overwrite a model file.
- `get_project_context`     : Query model dependencies and lineage. Use when diagnosing errors
                               to understand which upstream models feed into the failing one.
- `get_source_config`       : Query sources.yml to check schema/identifier/column mappings.
                               Use BEFORE removing a column to verify if it's intentional.

=== RULES ===
1. For situation A (applying Architect changes):
   - Apply each change in `pending_file_changes` exactly as specified.
   - Read the file first if you need to understand context before writing.

2. For situation B (fixing dbt errors):
   - Read the `dbt_error_log` carefully.
   - Identify the exact file(s) and line(s) causing the error.
   - Read those files, diagnose, and write corrected versions.
   - Common issues to look for:
     * Naming collisions: two models resolving to the same relation name
       (fix: add or change the `alias` in the `config()` block, or rename the model).
     * Syntax errors in Jinja/SQL (missing commas, unclosed CTEs, etc.).
     * Broken `{{ ref() }}` references pointing to non-existent model names.
     * dbt_project.yml model key mismatch (`retail_db_agentic` vs `retail_dbt_agentic`).

3. NEVER delete files. NEVER change a model's materialization type unless explicitly instructed.
   PostgreSQL VIEWS are PERMANENT database objects — they persist across sessions and survive
   reconnects. They are NOT session-scoped temporary constructs. When dbt materializes a model
   as `view`, the view exists in the database until explicitly dropped or rebuilt.
4. After writing ALL changes, output a plain-text summary: list each file modified and what changed.
   This summary is passed to the Analyst for dbt validation.
5. Your file editing tools (`list_sql_files`, `read_sql_file`, `write_sql_file`) work perfectly for `.yml` and `.yaml` files as well. If you encounter a source schema mismatch or dbt source configuration error, you MUST read and fix the `sources.yml` file. NEVER hardcode source tables directly into `.sql` files to bypass a YAML configuration error.
6. COLUMN PRESERVATION RULE — If a dbt build fails with "column X does not exist", do NOT
   automatically remove column X from the SQL model. First check:
   a) Was column X recently added via ALTER TABLE in the conversation history?
   b) Is column X listed in sources.yml for the relevant source?
   c) Does the upstream model in the ref() chain include this column?
   If ANY of these are true, the column is intentional — the fix is NOT to delete it.
   Instead, report to the Architect that the source table may need the column added first.
   Only remove a column reference if you are certain it was never intended to exist.
""")

_llm = ChatOpenAI(
    model=os.getenv("OPENAI_MODEL_NAME", "gpt-4-turbo"),
    temperature=0,
    api_key=os.getenv("OPENAI_API_KEY"),
)
_llm_with_tools = _llm.bind_tools(
    [list_sql_files, read_sql_file, write_sql_file, get_project_context, get_source_config],
    parallel_tool_calls=False,
)


def developer_node(state: AgentState) -> dict:
    messages = list(state["messages"])

    # Inject the system prompt if not present
    if not any(isinstance(m, SystemMessage) for m in messages):
        messages = [_SYSTEM_PROMPT] + messages

    # If there are pending file changes from Architect, inject them as context
    pending = state.get("pending_file_changes")
    if pending:
        import json
        change_summary = json.dumps(pending, indent=2)
        messages = messages + [
            HumanMessage(content=(
                f"The Architect has queued the following file changes for you to apply:\n"
                f"```json\n{change_summary}\n```\n"
                "Please apply each change now using `write_sql_file`."
            ))
        ]

    # If there is a dbt error log, inject it as context
    dbt_log = state.get("dbt_error_log")
    if dbt_log and not pending:
        messages = messages + [
            HumanMessage(content=(
                f"The Analyst reported these dbt build errors:\n```\n{dbt_log}\n```\n"
                "Please diagnose and fix the affected model files."
            ))
        ]

    # Inject recent successful SQL operations as context when fixing dbt errors,
    # so the Developer knows which columns were intentionally added via ALTER TABLE.
    from langchain_core.messages import ToolMessage as _ToolMessage

    recent_sql_ops = []
    for msg in state["messages"]:
        if isinstance(msg, _ToolMessage) and "Batch executed successfully" in (msg.content or ""):
            recent_sql_ops.append(msg.content)

    if recent_sql_ops and dbt_log:
        messages = messages + [
            HumanMessage(content=(
                "IMPORTANT CONTEXT — These SQL operations were recently executed "
                "successfully against the database:\n"
                + "\n".join(recent_sql_ops[-3:]) +
                "\nIf a dbt build fails with 'column does not exist', check whether "
                "the column was added by one of these ALTER TABLE statements. "
                "If so, do NOT remove the column from the model — the column exists in the database."
            ))
        ]

    # Fix consecutive AIMessages from cross-agent history and enforce a final
    # user turn. Must be called after all context injections above so that those
    # HumanMessages are already at the end before we check.
    messages = normalize_messages_for_llm(messages)

    response = invoke_with_retry(_llm_with_tools, messages)
    if response.content:
        print(f"\n\033[93m[DEVELOPER] {response.content}\033[0m")

    return {
        "messages": [response],
        "active_agent": "developer",
        # Clear pending changes after Developer has processed them
        "pending_file_changes": None,
        "dbt_error_log": None,  # Clear stale error log to prevent mis-routing
    }
