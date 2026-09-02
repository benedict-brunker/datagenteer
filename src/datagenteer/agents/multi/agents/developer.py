import re

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage

from datagenteer.config.settings import settings
from datagenteer.agents.multi.state import AgentState, normalize_messages_for_llm
from datagenteer.agents.multi.utils import invoke_with_retry
from datagenteer.metrics.multi import get_session
import datagenteer.agents.multi.event_emitter as emitter
from datagenteer.agents.multi.conversation_logger import log_event as _conv_log
from datagenteer.tools.file_editor import list_sql_files, read_sql_file, write_sql_file
from datagenteer.tools.project_context import get_project_context, get_source_config

_SYSTEM_PROMPT = SystemMessage(content="""You are the **Developer Agent** in a multi-agent Data Warehouse Evolution system.

Your responsibility is to READ and WRITE dbt SQL model files in the dbt models/ directory.
You are called in two situations:
  A) The Architect has queued `pending_file_changes` for you to apply.
  B) The Analyst has reported dbt build errors in `dbt_error_log` that you must fix.

=== YOUR TOOLS ===
- `list_sql_files(subpath)` : List .sql files under models/ (or a subdirectory).
- `read_sql_file(path)`     : Read a model file's current content.
- `write_sql_file(path, content)` : Overwrite a model file.
- `get_project_context`     : Query model dependencies and lineage.
- `get_source_config`       : Query sources.yml to check schema/identifier/column mappings.

=== RULES ===
1. For situation A (applying Architect changes):
   - Apply each change in `pending_file_changes` exactly as specified.
   - Read the file first if you need to understand context before writing.

2. For situation B (fixing dbt errors):
   - Read the `dbt_error_log` carefully.
   - Identify the exact file(s) and line(s) causing the error.
   - Read those files, diagnose, and write corrected versions.
   - Common issues: naming collisions, syntax errors, broken ref() references, dbt_project.yml key mismatches.

3. NEVER delete files. NEVER change a model's materialization type unless explicitly instructed.
4. After writing ALL changes, output a plain-text summary: list each file modified and what changed.
5. Your file editing tools work for .yml and .yaml files as well. Fix sources.yml if there are source configuration errors.
6. COLUMN PRESERVATION RULE — If a dbt build fails with "column X does not exist", do NOT
   automatically remove column X from the SQL model. First check whether it was intentionally added.
""")

_llm = ChatOpenAI(model=settings.openai_model, temperature=0)
_llm_with_tools = _llm.bind_tools(
    [list_sql_files, read_sql_file, write_sql_file, get_project_context, get_source_config],
    parallel_tool_calls=False,
)


def developer_node(state: AgentState) -> dict:
    session = get_session()
    if session:
        session.enter_node("developer")
    emitter.emit({"type": "agent_start", "agent": "developer", "text": "Applying file changes..."})

    messages = list(state["messages"])

    if not any(isinstance(m, SystemMessage) for m in messages):
        messages = [_SYSTEM_PROMPT] + messages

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

    dbt_log = state.get("dbt_error_log")
    if dbt_log and not pending:
        diagnostic_lines = []
        model_refs = re.findall(r'model\.\w+\.(\w+)', dbt_log)
        file_refs = re.findall(r'models/[\w/]+/(\w+)\.sql', dbt_log)
        compilation_refs = re.findall(r'(?:Compilation|Database) Error in model (\w+)', dbt_log)
        relation_refs = re.findall(r'relation "[\w.]*\.(\w+)" does not exist', dbt_log)
        failing_models = list(dict.fromkeys(model_refs + file_refs + compilation_refs + relation_refs))

        if failing_models:
            diagnostic_lines.append("=== STRUCTURED DIAGNOSTIC ===")
            for model_name in failing_models[:5]:
                try:
                    context = get_project_context.invoke({"model_name": model_name})
                    if "not found" not in context.lower():
                        diagnostic_lines.append(f"\n--- Model: {model_name} ---")
                        diagnostic_lines.append(context)
                except Exception:
                    pass
            diagnostic_lines.append("=== END DIAGNOSTIC ===")

        error_guidance = ""
        if "column" in dbt_log.lower() and "does not exist" in dbt_log.lower():
            error_guidance = (
                "\nERROR TYPE: Missing column. Before removing the column reference, "
                "check the STRUCTURED DIAGNOSTIC above."
            )
        elif "relation" in dbt_log.lower() and "does not exist" in dbt_log.lower():
            error_guidance = (
                "\nERROR TYPE: Missing relation/table. Check if the ref() target model exists."
            )
        elif "syntax error" in dbt_log.lower():
            error_guidance = (
                "\nERROR TYPE: SQL syntax error. Read the failing file and look for "
                "missing commas, unclosed parentheses, or malformed Jinja blocks."
            )

        diagnostic_block = "\n".join(diagnostic_lines) if diagnostic_lines else ""
        messages = messages + [
            HumanMessage(content=(
                f"The Analyst reported dbt build errors. Here is the structured diagnostic:\n\n"
                f"{diagnostic_block}\n\n"
                f"Raw error log:\n```\n{dbt_log}\n```\n"
                f"{error_guidance}\n\n"
                "Using the diagnostic above, please identify the exact file(s) causing the error, "
                "read them if needed, and write corrected versions."
            ))
        ]

    recent_sql_ops = []
    for msg in state["messages"]:
        if isinstance(msg, ToolMessage) and "Batch executed successfully" in (msg.content or ""):
            recent_sql_ops.append(msg.content)

    if recent_sql_ops and dbt_log:
        messages = messages + [
            HumanMessage(content=(
                "IMPORTANT CONTEXT — These SQL operations were recently executed successfully:\n"
                + "\n".join(recent_sql_ops[-3:]) +
                "\nIf a dbt build fails with 'column does not exist', check whether "
                "the column was added by one of these ALTER TABLE statements."
            ))
        ]

    messages = normalize_messages_for_llm(messages)
    response = invoke_with_retry(_llm_with_tools, messages)

    _conv_log("llm_response", "developer", {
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
            emitter.emit({"type": "tool_call", "agent": "developer", "tool": tc["name"]})

    if response.content:
        print(f"\n\033[93m[DEVELOPER] {response.content}\033[0m")
        emitter.emit({"type": "agent_msg", "agent": "developer", "text": response.content})

    if session:
        session.exit_node()

    return {
        "messages": [response],
        "active_agent": "developer",
        "pending_file_changes": None,
        "dbt_error_log": None,
    }
