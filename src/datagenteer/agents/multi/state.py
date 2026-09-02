from typing import Annotated, List, Optional
from typing_extensions import TypedDict
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    messages: Annotated[List[BaseMessage], add_messages]
    dbt_error_log: Optional[str]
    pending_file_changes: Optional[List[dict]]
    revision_count: int
    active_agent: str
    route_to: Optional[str]


def normalize_messages_for_llm(messages: list, max_messages: int = 30) -> list:
    """Normalize and trim the message sequence for OpenAI-compatible LLMs."""
    if len(messages) <= max_messages:
        return _truncate_tool_messages(list(messages))

    system_msgs = [m for m in messages if isinstance(m, SystemMessage)]
    non_system = [m for m in messages if not isinstance(m, SystemMessage)]
    recent = list(non_system[-max_messages:])

    while recent and isinstance(recent[0], ToolMessage):
        leading_tool_ids = set()
        for msg in recent:
            if not isinstance(msg, ToolMessage):
                break
            leading_tool_ids.add(msg.tool_call_id)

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
            while recent and isinstance(recent[0], ToolMessage):
                recent.pop(0)
            break

        recent = list(non_system[parent_ai_idx:cutoff_idx]) + recent
        break

    trimmed_count = len(non_system) - len(recent)
    result = list(system_msgs)

    if trimmed_count > 0:
        result.append(HumanMessage(content=(
            f"[CONTEXT NOTE: {trimmed_count} earlier messages have been trimmed "
            f"to manage context size. The most recent {max_messages} messages follow.]"
        )))

    result.extend(recent)
    return _truncate_tool_messages(result)


_TOOL_MSG_MAX_CHARS = 4000


def _truncate_tool_messages(messages: list) -> list:
    result = []
    for msg in messages:
        if isinstance(msg, ToolMessage) and msg.content and len(msg.content) > _TOOL_MSG_MAX_CHARS:
            if "... [TRUNCATED:" in msg.content:
                result.append(msg)
                continue
            head = msg.content[:2500]
            tail = msg.content[-1500:]
            truncated_content = (
                f"{head}\n\n"
                f"... [TRUNCATED: {len(msg.content) - 4000} characters omitted] ...\n\n"
                f"{tail}"
            )
            new_msg = ToolMessage(
                content=truncated_content,
                tool_call_id=msg.tool_call_id,
                name=getattr(msg, 'name', None),
            )
            result.append(new_msg)
        else:
            result.append(msg)
    return result
