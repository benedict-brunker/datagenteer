
from __future__ import annotations

##standard
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

##langchain
from langchain_core.messages import HumanMessage, AIMessage, BaseMessage, ToolMessage

##core dbt tools and session metrics
from app.tools.core.dbt_edit_tools import apply_dbt_file_change, create_dbt_file
from app.tools.core.dbt_run_tools import run_dbt_compile, run_dbt_build
from app.metrics import start_metrics_session, get_metrics_session, end_metrics_session

##baseline agent
from app.agents.baseline_agent import agent



#-------------------------------CLI commands----------------------------------------------

EXIT_COMMANDS = {"exit", "quit", "q"}
HELP_COMMANDS = {"help", "/help"}
HISTORY_COMMANDS = {"history", "/history"}
CLEAR_COMMANDS = {"clear", "/clear"}
SAVE_COMMANDS = {"save", "/save"}

APPROVE_COMMANDS = {"approve", "approve = true", "yes, apply it", "yes apply it"}
REJECT_COMMANDS = {"reject", "approve = false", "no, cancel", "cancel"}

#DEBUG_STREAM = True


#---------------------------------Session state---------------------------------------------

@dataclass
class PendingApproval:
    """
    Stores the exact action waiting for user approval.
    """
    approval_type: str
    request_summary: str
    original_user_request: str

    #file-change fields
    relative_path: str = ""
    new_content: str = ""
    preview_diff: str = ""

    #command-execution fields
    command_name: str = ""
    command_args: Dict[str, Any] = field(default_factory=dict)

    status: str = "pending"


@dataclass
class CLISessionState:
    """
    Keeps all state for the current CLI session.
    """
    messages: List[BaseMessage] = field(default_factory=list)
    pending_approval: Optional[PendingApproval] = None
    session_id: str = field(
        default_factory=lambda: datetime.now().strftime("%Y%m%d_%H%M%S")
    )
    final_task_status: str = "in_progress"


#----------------------------------Paths--------------------------------------------

def get_history_dir() -> Path:
    """
    Directory where JSON history files will be stored: baseline_agent/outputs/logs/cli_sessions/

    """
    #this file is expected to live in: baseline_agent/app/cli/agent_chat_cli.py
    project_root = Path(__file__).resolve().parents[2]
    history_dir = project_root / "outputs" / "logs" / "cli_sessions"
    history_dir.mkdir(parents=True, exist_ok=True)
    return history_dir


def get_history_file_path(session_id: str) -> Path:
    """
    Build the JSON file path for the current session.
    """
    return get_history_dir() / f"cli_session_{session_id}.json"


def infer_model_name_from_relative_path(relative_path: str) -> str:
    """
    Infer a dbt model selector from a model file path.

    Example:
    models/normalized/gold/star/g_dim_customers.sql -> g_dim_customers
    """
    return Path(relative_path).stem


#---------------------------------Printing helpers--------------------------------------------

def print_banner() -> None:
    print("=" * 72)
    print("Baseline Agent Interactive CLI")
    print("Type a request and press Enter.")
    print("Commands: help, history, clear, save, exit")
    print("=" * 72)


def print_help() -> None:
    print(
        "\nAvailable commands:\n"
        "  help      Show this help message\n"
        "  history   Print the stored conversation history\n"
        "  clear     Clear the current session history\n"
        "  save      Save the current session history to JSON now\n"
        "  exit      Exit the CLI\n"
        "\nApproval commands:\n"
        "  approve   Approve the pending change\n"
        "  reject    Reject the pending change\n"
        "\nNotes:\n"
        "  - Full session history is stored in memory\n"
        "  - Session history is also written to JSON\n"
        "  - Approval is handled by the CLI as a lightweight checkpoint\n"
    )


def print_history(messages: List[BaseMessage]) -> None:
    """
    Print the current conversation history in a readable way.
    """
    if not messages:
        print("\nNo history stored yet.")
        return

    print("\nStored session history:")
    print("-" * 72)

    for i, msg in enumerate(messages, start=1):
        if isinstance(msg, HumanMessage):
            role = "User"
        elif isinstance(msg, AIMessage):
            role = "Agent"
        else:
            role = msg.__class__.__name__

        print(f"{i:02d}. {role}:")
        print(msg.content)
        print("-" * 72)


def read_user_input() -> Optional[str]:
    """
    Read one line from the terminal.

    Returns None when the user exits with Ctrl+C or Ctrl+D.
    """
    try:
        return input("\nYou > ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nSession closed.")
        return None


#-------------------------------detect compile success--------------------------------

def dbt_command_succeeded(result_text: str) -> bool:
    """
    Simple parser for dbt tool responses.

    Returns True when the tool reports a SUCCESS status.
    """
    return "[dbt compile] Status: SUCCESS" in result_text or "[dbt build] Status: SUCCESS" in result_text



# -------------------------JSON history persistence-----------------------------------------------------

def serialise_messages(messages: List[BaseMessage]) -> List[Dict[str, Any]]:
    """
    Convert LangChain message objects into JSON-friendly dictionaries.
    """
    serialised: List[Dict[str, Any]] = []

    for msg in messages:
        if isinstance(msg, HumanMessage):
            role = "human"
        elif isinstance(msg, AIMessage):
            role = "ai"
        else:
            role = msg.__class__.__name__.lower()

        serialised.append(
            {
                "role": role,
                "content": msg.content,
            }
        )

    return serialised


def save_history_to_json(session_state: CLISessionState) -> Path:
    """
    Save the current session state to a JSON file.

    This file is overwritten each time so the latest state is always preserved.
    """
    output_path = get_history_file_path(session_state.session_id)

    payload = {
        "session_id": session_state.session_id,
        "saved_at": datetime.now().isoformat(),
        "pending_approval": (
            {
                "approval_type": session_state.pending_approval.approval_type,
                "request_summary": session_state.pending_approval.request_summary,
                "original_user_request": session_state.pending_approval.original_user_request,

                # file-change fields
                "relative_path": session_state.pending_approval.relative_path,
                "new_content": session_state.pending_approval.new_content,
                "preview_diff": session_state.pending_approval.preview_diff,

                # command-execution fields
                "command_name": session_state.pending_approval.command_name,
                "command_args": session_state.pending_approval.command_args,

                "status": session_state.pending_approval.status,
            }
            if session_state.pending_approval
            else None
        ),
        "messages": serialise_messages(session_state.messages),
    }

    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return output_path



#--------------------------------- Approval detection---------------------------------------------

def response_requires_approval(text: str) -> bool:
    """
    Decide whether the assistant response is asking for explicit approval.

    This is intentionally simple for the baseline: It detects common phrases rather than building a complex workflow engine.
    """
    lowered = text.lower()

    approval_markers = [
        "approval required",
        "explicit approval",
        "reply with approve",
        "approve to continue",
        "awaiting approval",
        "requires approval",
        "before applying",
        "please review the proposed change",
        "let me know if you approve",
        "approve it to be applied",
        "do you approve",
        "proposed change",
        "would you like me to proceed",
        "please confirm if you would like me to run",
        "please confirm if you would like me to proceed",
        "please confirm if you approve",
    ]

    return any(marker in lowered for marker in approval_markers)


def infer_pending_command_from_text(user_input: str) -> Optional[Dict[str, Any]]:
    """
    Infer a dbt command approval request from the user's text.

    Minimal baseline support:
    - dbt build
    - dbt build --full-refresh
    - dbt compile
    """
    text = user_input.lower().strip()

    if "dbt build" in text:
        command_args: Dict[str, Any] = {}

        if "--full-refresh" in text:
            command_args["full_refresh"] = True

        return {
            "command_name": "run_dbt_build",
            "command_args": command_args,
            "request_summary": "Pending approval for dbt build command execution.",
        }

    if "dbt compile" in text:
        return {
            "command_name": "run_dbt_compile",
            "command_args": {},
            "request_summary": "Pending approval for dbt compile command execution.",
        }

    return None


#-----------------------------Token counts--------------------------------
def record_ai_message_usage(last_message: AIMessage) -> None:
    """
    Record token usage from streamed AIMessage 
    """
    metrics_session = get_metrics_session()
    if not metrics_session:
        return

    usage = getattr(last_message, "usage_metadata", None) or {}
    response_metadata = getattr(last_message, "response_metadata", None) or {}

    prompt_tokens = usage.get("input_tokens", 0)
    completion_tokens = usage.get("output_tokens", 0)
    model_name = response_metadata.get("model_name") or "gpt-4o-mini"

    if prompt_tokens or completion_tokens:
        metrics_session.record_llm_usage(
            model_name=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )


#-----------------------------Agent interaction--------------------------------
def stream_agent_response(messages: List[BaseMessage]) -> Dict[str, Any]:
    """
    Send the full conversation history to the agent and stream the response.

    This function also captures metadata needed by the CLI workflow:
    - token usage from streamed AI messages
    - tool requests made by the agent
    - proposal-iteration count when a dbt file preview is requested
    - preview file metadata and raw diff output for approval handling

    Returns:
        A dictionary containing:
        - final_text: final assistant response text shown in the CLI
        - relative_path: target dbt file path from preview_dbt_file_change
        - new_content: proposed file content from preview_dbt_file_change
        - preview_diff: raw unified diff returned by the preview tool
    """
    final_text = ""
    captured_relative_path = None
    captured_new_content = None
    captured_preview_diff = None

    print("\nAgent >")

    for step in agent.stream(
        {"messages": messages},
        stream_mode="values",
    ):
        current_messages = step.get("messages", [])
        if not current_messages:
            continue
        
        #last message in each streamed step is the most recent state update
        last_message = current_messages[-1]
        
        #record token usage for each streamed AI message
        if isinstance(last_message, AIMessage):
            record_ai_message_usage(last_message)

        #tool requests made by the agent during reasoning
        tool_calls = getattr(last_message, "tool_calls", None)
        if tool_calls:
            metrics_session = get_metrics_session()

            for tc in tool_calls:
                tool_name = tc.get("name")
                tool_args = tc.get("args", {})

                ##request-level metric: tool chosen by the agent
                if metrics_session and tool_name:
                    metrics_session.record_tool_request(tool_name)

                # If the agent requested a preview of a dbt file change,
                ##capture the target file and proposed content so the CLI
                ##can later store a pending approval action.
                if tool_name in {"preview_dbt_file_change", "preview_dbt_file_creation"}:
                    if metrics_session:
                        metrics_session.record_proposal_iteration()

                    captured_relative_path = tool_args.get("relative_path")
                    captured_new_content = tool_args.get("new_content")

        # Capture the raw unified diff returned by the preview tool.
        # This is used later by the approval workflow so the exact proposed
        ##change can be reviewed and, if approved, applied as previewed.
        if isinstance(last_message, ToolMessage):
            tool_output = str(last_message.content)

            if (
                captured_relative_path
                and "--- before/" in tool_output
                and "+++ after/" in tool_output
            ):
                captured_preview_diff = tool_output
            elif (
                captured_relative_path
                and "=== DBT FILE CREATION PREVIEW ===" in tool_output
            ):
                captured_preview_diff = tool_output

        #latest text content for normal CLI display and history storage
        if hasattr(last_message, "content") and isinstance(last_message.content, str):
            final_text = last_message.content

    print(final_text if final_text else "[No final text returned]")

    return {
        "final_text": final_text,
        "relative_path": captured_relative_path,
        "new_content": captured_new_content,
        "preview_diff": captured_preview_diff,
    }


def process_normal_user_turn(
    user_input: str,
    session_state: CLISessionState,
) -> None:
    """
    Process one standard user turn in the CLI session.

    This function:
    - stores the user's message
    - sends the full conversation history to the agent
    - stores the final assistant response
    - creates a pending approval action when needed
    - updates session status for completed non-approval turns
    - saves the current session history to JSON
    """

    metrics_session = get_metrics_session()

    # Count any additional human input after the initial prompt as guidance,
    # and count the review time since the last agent response as human duration.
    if session_state.messages and metrics_session:
        metrics_session.record_human_response_time(reason="guidance")
        metrics_session.record_guidance_turn()

    # If the user gives guidance while approval is pending, close the pending state
    # without double-counting human duration through the old approval timer.
    if session_state.pending_approval is not None:
        session_state.pending_approval = None

    #store the new user message in the session history
    session_state.messages.append(HumanMessage(content=user_input))

    #send the full conversation history to the agent
    response_data = stream_agent_response(session_state.messages)
    if metrics_session:
        metrics_session.mark_agent_response_finished()
    final_response = response_data["final_text"]

    #store the final assistant response in the session history
    session_state.messages.append(AIMessage(content=final_response))

    #Detect if the assistant is asking for approval
    if response_requires_approval(final_response):
        command_info = infer_pending_command_from_text(user_input)

        # File-change approval:
        ##store the proposed file path, new content, and raw diff so the
        ##CLI can apply the exact reviewed change if approved later
        if response_data["preview_diff"]:
            session_state.pending_approval = PendingApproval(
                approval_type="file_change",
                request_summary="Pending dbt file change awaiting explicit approval.",
                original_user_request=user_input,
                relative_path=response_data["relative_path"] or "",
                new_content=response_data["new_content"] or "",
                preview_diff=response_data["preview_diff"] or "",
            )

        # Command-execution approval:
        ##store the inferred command name and arguments so the CLI can
        ##execute the approved command later without re-inferring it
        elif command_info and command_info.get("command_name"):
            session_state.pending_approval = PendingApproval(
                approval_type="command_execution",
                request_summary=command_info["request_summary"],
                original_user_request=user_input,
                command_name=command_info["command_name"],
                command_args=command_info["command_args"],
            )

        # Fallback approval case:
        ##approval was requested, but the command details could not be
        ##safely inferred from the current turn
        else:
            print("\n[CLI] Approval-like language detected, but no concrete pending action was staged.")
            print("[CLI] No pending approval recorded.")
            session_state.pending_approval = None

        if session_state.pending_approval is not None:
            print("\n[CLI] Pending approval recorded. Type 'approve' or 'reject'.")
    else:
        print("\n[DEBUG] No approval marker detected in the agent response.")


    # mark a direct non-approval turn as successful when it
    ##completes without entering a pending approval state or error path
    if (
        session_state.pending_approval is None
        and session_state.final_task_status == "in_progress"
        and not final_response.lower().startswith("an error occurred")
    ):
        session_state.final_task_status = "success"

    #persist the session
    save_path = save_history_to_json(session_state)
    print(f"\n[CLI] Session history saved to: {save_path}")


def process_approval_turn(
    approved: bool,
    session_state: CLISessionState,
) -> None:
    """
    Process an approval or rejection decision for the current pending action.

    This function handles both approval types used by the CLI:
    - file_change: apply a previously previewed dbt file change, then validate it
    - command_execution: run a stored dbt command after explicit approval

    It also:
    - updates human-review metrics
    - records approvals or rejections
    - updates session status
    - saves the latest session history to JSON
    """
    pending = session_state.pending_approval
    metrics_session = get_metrics_session()

    if pending is None:
        print("\n[CLI] There is no pending approval request.")
        return

    # Count the time between the last agent response and this human approval/rejection.
    if metrics_session:
        metrics_session.record_human_response_time(
            reason="approval" if approved else "rejection"
        )

    # Rejection path: record the rejection, clear the pending action,
    ##and do not execute or apply anything
    if not approved:
        if metrics_session:
            ##metrics_session.end_human_review(outcome="rejected") ##old logic
            metrics_session.record_rejection()

        ##store a rejection message that reflects the type of pending action
        if pending.approval_type == "file_change":
            rejection_message = (
                f"Rejected. Do not apply the proposed dbt change for "
                f"'{pending.relative_path}'."
            )
        else:
            rejection_message = (
                f"Rejected. Do not execute the pending command action: "
                f"'{pending.command_name}'."
            )

        session_state.messages.append(HumanMessage(content=rejection_message))
        session_state.messages.append(AIMessage(content="Change rejected by user. No file changes were applied."))

        pending.status = "rejected"
        session_state.pending_approval = None
        session_state.final_task_status = "rejected"

        save_path = save_history_to_json(session_state)
        print(f"\n[CLI] Rejection recorded. Session history saved to: {save_path}")
        return


    # Approval path: record approval metrics, then execute the stored
    ##action depending on type (command or a file change)
    if approved:
        if metrics_session:
            ##metrics_session.end_human_review(outcome="approved") ##old logic
            metrics_session.record_approval()

        ##safety check for malformed command approvals:
        ##if the command metadata is incomplete, do not continue
        if pending.approval_type == "command_execution" and not pending.command_name:
            session_state.pending_approval = None
            session_state.final_task_status = "command_failed"

            error_text = "Error: pending command approval is missing a command name."
            print(f"\nAgent > {error_text}")
            session_state.messages.append(AIMessage(content=error_text))

            save_path = save_history_to_json(session_state)
            print(f"\n[CLI] Approval attempt saved to: {save_path}")
            return

        ##run the stored dbt command directly after explicit approval
        if pending.approval_type == "command_execution":
            approval_message = (
                f"Approved. Execute the pending command action "
                f"'{pending.command_name}' with args {pending.command_args}."
            )
            session_state.messages.append(HumanMessage(content=approval_message))

            print("\n[CLI] Executing the approved command directly...")

            if pending.command_name == "run_dbt_build":
                command_result = run_dbt_build.invoke(pending.command_args)
            elif pending.command_name == "run_dbt_compile":
                command_result = run_dbt_compile.invoke(pending.command_args)
            else:
                command_result = (
                    f"Error: unsupported pending command '{pending.command_name}'."
                )

            print(f"\nAgent > {command_result}")
            session_state.messages.append(AIMessage(content=command_result))

            pending.status = "approved"
            session_state.pending_approval = None

            if (
                str(command_result).startswith("Error")
                or not dbt_command_succeeded(str(command_result))
            ):
                session_state.final_task_status = "command_failed"
            else:
                session_state.final_task_status = "success"

            save_path = save_history_to_json(session_state)
            print(f"\n[CLI] Command approval completed. Session history saved to: {save_path}")
            return
        
        ##safety check for malformed file-change approvals:
        ##if the preview metadata is incomplete, do not continue       
        if pending.approval_type == "file_change" and not pending.relative_path:
            session_state.pending_approval = None
            session_state.final_task_status = "apply_failed"

            error_text = "Error: pending file-change approval is missing a target file path."
            print(f"\nAgent > {error_text}")
            session_state.messages.append(AIMessage(content=error_text))

            save_path = save_history_to_json(session_state)
            print(f"\n[CLI] Approval attempt saved to: {save_path}")
            return

        #File-change approval: apply the exact reviewed change that was previously previewed
        approval_message = (
            f"Approved. Apply the previously previewed dbt file change for "
            f"'{pending.relative_path}' exactly as previewed."
        )
        session_state.messages.append(HumanMessage(content=approval_message))

        is_creation_preview = "=== DBT FILE CREATION PREVIEW ===" in pending.preview_diff

        if is_creation_preview:
            print("\n[CLI] Creating the approved file directly...")

            if metrics_session:
                metrics_session.record_tool_execution("create_dbt_file")

            apply_result = create_dbt_file.invoke(
                {
                    "relative_path": pending.relative_path,
                    "new_content": pending.new_content,
                    "approved": True,
                }
            )
        else:
            print("\n[CLI] Applying the stored approved change directly...")

            ##apply the approved file change
            if metrics_session:
                metrics_session.record_tool_execution("apply_dbt_file_change")

            apply_result = apply_dbt_file_change.invoke(
                {
                    "relative_path": pending.relative_path,
                    "new_content": pending.new_content,
                    "approved": True,
                }
            )
            

        print(f"\nAgent > {apply_result}")
        session_state.messages.append(AIMessage(content=apply_result))

        #stop if the file apply step failed
        if str(apply_result).startswith("Error") or "Change not applied" in str(apply_result):
            pending.status = "apply_failed"
            session_state.pending_approval = None
            session_state.final_task_status = "apply_failed"

            save_path = save_history_to_json(session_state)
            print(f"\n[CLI] Approval attempt saved to: {save_path}")
            return

        ##run scoped compile for the affected model
        model_name = infer_model_name_from_relative_path(pending.relative_path)

        print(f"\n[CLI] Running scoped dbt compile for: {model_name}")

        compile_result = run_dbt_compile.invoke(
            {
                "select": model_name,
            }
        )

        print(f"\nAgent > {compile_result}")
        session_state.messages.append(AIMessage(content=compile_result))

        #stop if compile failed
        if not dbt_command_succeeded(str(compile_result)):
            pending.status = "compile_failed"
            session_state.pending_approval = None
            session_state.final_task_status = "compile_failed"

            save_path = save_history_to_json(session_state)
            print(f"\n[CLI] Compile failed. Session history saved to: {save_path}")
            return

        ##run scoped build only if compile succeeded
        print(f"\n[CLI] Running scoped dbt build for: {model_name}")

        build_result = run_dbt_build.invoke(
            {
                "select": model_name,
            }
        )

        print(f"\nAgent > {build_result}")
        session_state.messages.append(AIMessage(content=build_result))

        ##stop if build failed
        if not dbt_command_succeeded(str(build_result)):
            pending.status = "build_failed"
            session_state.pending_approval = None
            session_state.final_task_status = "build_failed"

            save_path = save_history_to_json(session_state)
            print(f"\n[CLI] Build failed. Session history saved to: {save_path}")
            return

        ##mark the approval workflow as completed successfully
        pending.status = "approved"
        session_state.pending_approval = None
        session_state.final_task_status = "success"

        save_path = save_history_to_json(session_state)
        print(f"\n[CLI] Approval completed. Session history saved to: {save_path}")



#-----------------------------------Main loop------------------------------------

def run_cli() -> int:
    """
    Run the interactive baseline-agent CLI session.

    This function:
    - prints the CLI banner
    - creates a new session state and metrics session
    - reads user input in a loop
    - routes commands such as help, save, approve, and reject
    - processes normal user turns through the agent
    - saves session history and finalises metrics on exit
    """
    print_banner()

    ##initialise in-memory session state and a matching metrics session
    session_state = CLISessionState()
    start_metrics_session(session_label=f"baseline_cli_{session_state.session_id}")

    while True:
        user_input = read_user_input()

        
        # Exit path for Ctrl+C / Ctrl+D:
        ##save the latest session state and finalise metrics
        if user_input is None:
            save_path = save_history_to_json(session_state)
            print(f"[CLI] Final session history saved to: {save_path}")

            final_status = (
                session_state.final_task_status
                if session_state.final_task_status != "in_progress"
                else "abandoned"
            )
            end_metrics_session(final_task_status=final_status)
            return 0

        ##ignore empty input lines
        if not user_input:
            continue

        lowered = user_input.lower()

        # Exit
        if lowered in EXIT_COMMANDS:
            save_path = save_history_to_json(session_state)
            print(f"\n[CLI] Final session history saved to: {save_path}")

            final_status = (
                session_state.final_task_status
                if session_state.final_task_status != "in_progress"
                else "abandoned"
            )
            end_metrics_session(final_task_status=final_status)

            print("Exiting CLI.")
            return 0

        # Help
        if lowered in HELP_COMMANDS:
            print_help()
            continue

        # History 
        if lowered in HISTORY_COMMANDS:
            print_history(session_state.messages)
            continue

        # Clear command:
        ##reset in-memory session history and pending approval state
        if lowered in CLEAR_COMMANDS:
            session_state.messages.clear()
            session_state.pending_approval = None
            save_path = save_history_to_json(session_state)
            print("\n[CLI] Session history cleared.")
            print(f"[CLI] Empty session saved to: {save_path}")
            continue

        # Manual save
        if lowered in SAVE_COMMANDS:
            save_path = save_history_to_json(session_state)
            print(f"\n[CLI] Session history saved to: {save_path}")
            continue

        # Approval / rejection for pending actions
        if lowered in APPROVE_COMMANDS:
            process_approval_turn(approved=True, session_state=session_state)
            continue

        if lowered in REJECT_COMMANDS:
            process_approval_turn(approved=False, session_state=session_state)
            continue

        # Standard user turn:
        ##send the request through the normal agent workflow
        try:
            process_normal_user_turn(
                user_input=user_input,
                session_state=session_state,
            )

        # Error path: store the failure in history
        except KeyboardInterrupt:
            error_text = (
                "Request interrupted. The model request may have been waiting on a retry "
                "after a rate-limit response."
            )
            print(f"\nAgent > {error_text}")

            session_state.final_task_status = "abandoned"

            session_state.messages.append(HumanMessage(content=user_input))
            session_state.messages.append(AIMessage(content=error_text))

            save_path = save_history_to_json(session_state)
            print(f"\n[CLI] Session history saved to: {save_path}")

        except Exception as exc:
            exc_text = str(exc)

            if "429" in exc_text or "Too Many Requests" in exc_text:
                error_text = (
                    "Rate limit reached while calling the model API. "
                    "Please wait a moment and try again."
                )
            else:
                error_text = f"An error occurred while processing the request: {exc}"

            print(f"\nAgent > {error_text}")

            session_state.final_task_status = "error"

            session_state.messages.append(HumanMessage(content=user_input))
            session_state.messages.append(AIMessage(content=error_text))

            save_path = save_history_to_json(session_state)
            print(f"\n[CLI] Session history saved to: {save_path}")

    return 0


if __name__ == "__main__":
    sys.exit(run_cli())