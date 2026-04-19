from typing import Annotated, List, Optional
from typing_extensions import TypedDict
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    # Full conversation / tool-call history across all agents
    messages: Annotated[List[BaseMessage], add_messages]

    # Raw STDOUT+STDERR from the last `dbt build` run; populated by Analyst
    dbt_error_log: Optional[str]

    # File changes queued by the Architect for the Developer to action
    # Each entry: {"path": "models/normalized/gold/star/g_fct_sales.sql", "content": "..."}
    pending_file_changes: Optional[List[dict]]

    # How many consecutive QA / dbt-repair cycles have failed (stalemate guard)
    revision_count: int

    # Tracks which agent is currently driving the graph (used for routing)
    active_agent: str

    # Explicit delegation target set by the Architect when it cannot service a
    # request itself (e.g. "analyst" for a dbt health-check).
    # Consumed by route_after_architect; cleared to None by the receiving agent.
    route_to: Optional[str]


def normalize_messages_for_llm(messages: list, max_messages: int = 30) -> list:
    """Normalize and trim the message sequence for OpenAI-compatible LLMs.

    Strategies:
    1. Always preserve the SystemMessage (first message).
    2. Always preserve the most recent `max_messages` messages.
    3. Truncate oversized ToolMessage content (e.g. schema dumps, dbt logs)
       to a reasonable limit to avoid blowing up the context window.
    4. Between the SystemMessage and the recent window, insert a summary
       marker so the LLM knows history was trimmed.
    """
    from langchain_core.messages import SystemMessage, ToolMessage, HumanMessage

    if len(messages) <= max_messages:
        # Short enough — just truncate oversized tool results
        return _truncate_tool_messages(list(messages))

    # Separate system message(s) from the rest
    system_msgs = [m for m in messages if isinstance(m, SystemMessage)]
    non_system = [m for m in messages if not isinstance(m, SystemMessage)]

    # Keep the most recent max_messages from non-system messages
    recent = list(non_system[-max_messages:])

    # Repair orphaned ToolMessages at the start of the window.
    # If recent[0] is a ToolMessage, the AIMessage that issued the tool_call
    # was cut off by the trim. Walk backward in non_system to find it and
    # prepend it (along with any sibling ToolMessages) so the sequence is valid.
    while recent and isinstance(recent[0], ToolMessage):
        # Collect all leading ToolMessages to find their parent AIMessage
        leading_tool_ids = set()
        for msg in recent:
            if not isinstance(msg, ToolMessage):
                break
            leading_tool_ids.add(msg.tool_call_id)

        # Search backward in non_system for the AIMessage whose tool_calls
        # match the leading ToolMessages
        cutoff_idx = len(non_system) - len(recent)
        parent_ai_idx = None
        for i in range(cutoff_idx - 1, -1, -1):
            candidate = non_system[i]
            if isinstance(candidate, AIMessage) and getattr(candidate, "tool_calls", None):
                candidate_ids = {tc["id"] for tc in candidate.tool_calls}
                if candidate_ids & leading_tool_ids:
                    parent_ai_idx = i
                    break

        if parent_ai_idx is None:
            # No parent found — drop the orphaned ToolMessages to avoid API errors
            while recent and isinstance(recent[0], ToolMessage):
                recent.pop(0)
            break

        # Prepend everything from parent_ai_idx up to (not including) cutoff_idx
        recent = list(non_system[parent_ai_idx:cutoff_idx]) + recent
        break

    # Check if we actually trimmed anything (recalculate after possible expansion)
    trimmed_count = len(non_system) - len(recent)

    result = list(system_msgs)

    if trimmed_count > 0:
        # Insert a summary marker so the LLM knows context was trimmed
        result.append(HumanMessage(content=(
            f"[CONTEXT NOTE: {trimmed_count} earlier messages have been trimmed "
            f"to manage context size. The most recent {max_messages} messages follow.]"
        )))

    result.extend(recent)

    return _truncate_tool_messages(result)


# Maximum characters to keep in a single ToolMessage content
_TOOL_MSG_MAX_CHARS = 4000


def _truncate_tool_messages(messages: list) -> list:
    """Truncate oversized ToolMessage content to prevent token explosion.

    Large tool results (schema dumps, dbt logs) are truncated to
    _TOOL_MSG_MAX_CHARS characters, preserving the beginning and end
    so the LLM can see both the header and any error summary.
    """
    from langchain_core.messages import ToolMessage

    result = []
    for msg in messages:
        if isinstance(msg, ToolMessage) and msg.content and len(msg.content) > _TOOL_MSG_MAX_CHARS:
            # Skip if already truncated in a previous pass
            if "... [TRUNCATED:" in msg.content:
                result.append(msg)
                continue
            # Keep first 2500 chars + last 1500 chars with a truncation marker
            head = msg.content[:2500]
            tail = msg.content[-1500:]
            truncated_content = (
                f"{head}\n\n"
                f"... [TRUNCATED: {len(msg.content) - 4000} characters omitted] ...\n\n"
                f"{tail}"
            )
            # Create a new ToolMessage with truncated content
            # ToolMessage requires tool_call_id, so we must preserve it
            new_msg = ToolMessage(
                content=truncated_content,
                tool_call_id=msg.tool_call_id,
                name=getattr(msg, 'name', None),
            )
            result.append(new_msg)
        else:
            result.append(msg)
    return result
