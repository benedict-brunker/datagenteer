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


def normalize_messages_for_llm(messages: list) -> list:
    """Normalize the message sequence for OpenAI-compatible LLMs.

    OpenAI is lenient with consecutive AIMessages and does not require strict
    turn-alternation.  This function is kept as a thin pass-through so every
    agent node has a consistent call site — future provider-specific logic can
    be added here without touching individual agent files.
    """
    return list(messages)
