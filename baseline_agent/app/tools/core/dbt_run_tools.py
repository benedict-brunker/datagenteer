from pathlib import Path
from typing import Optional
import os
import re
import subprocess

from langchain_core.tools import tool

##customed imports
from app.tools.core.dbt_git_guard import ensure_dbt_changes_allowed
from app.metrics import get_metrics_session

##-----------------------------environment setup-----------------------------
from app.config.load_env_vars import load_env_vars
load_env_vars()

#external dbt project path from .env
DBT_PROJECT_PATH = os.getenv("DBT_PROJECT_PATH")

#external dbt wrapper path to capture branch, commit, author.
DBT_WRAPPER_PATH = os.getenv("DBT_WRAPPER_PATH")

if not DBT_PROJECT_PATH:
    raise ValueError("DBT_PROJECT_PATH was not found in environment variables.")

if not DBT_WRAPPER_PATH:
    raise ValueError("DBT_WRAPPER_PATH was not found in environment variables.")

#resolve the absolute path to the dbt project root
DBT_PROJECT_ROOT = Path(DBT_PROJECT_PATH).resolve()


##-----------------------------Log parsing helpers-----------------------------
def _parse_dbt_errors(log_text: str) -> list[str]:
    """
    Extract only dbt error lines from the log

    This function is adapted from the multi-agent dbt executor error parser.
    It helps the baseline agent focus on the most relevant error lines
    instead of reading the entire log first.
    """
    errors = []

    for raw_line in log_text.splitlines():
        line = raw_line.strip()

        if not line:
            continue

        lower_line = line.lower()

        #skip final summary/counter lines such as: PASS=3 WARN=0 ERROR=0 SKIP=0 ...
        if re.search(r"\bpass=\d+\b", lower_line) and re.search(r"\berror=\d+\b", lower_line):
            continue

        #keep genuine dbt error patterns
        if re.search(r"\b(compilation error|database error|runtime error)\b", lower_line):
            errors.append(line)
            continue

        ##keep lines that explicitly say an error was encountered
        if re.search(r"\b(encountered an error|failed with)\b", lower_line):
            errors.append(line)
            continue

        ##keep standalone ERROR lines but not summary counters like ERROR=0
        if re.search(r"\berror\b", lower_line) and not re.search(r"\berror=\d+\b", lower_line):
            errors.append(line)

    return errors

def _parse_dbt_warnings(log_text: str) -> list[str]:
    """
    Extract dbt warning lines from the log.

    This is intended to capture warning messages such as:
    - [WARNING]&#58; Configuration paths exist ...
    while avoiding summary counters like WARN=0.
    """
    warnings = []

    for raw_line in log_text.splitlines():
        line = raw_line.strip()

        if not line:
            continue

        lower_line = line.lower()

        #skip summary/counter lines such as:Done PASS=3 WARN=0 ERROR=0 ...
        if re.search(r"\bpass=\d+\b", lower_line) and re.search(r"\bwarn=\d+\b", lower_line):
            continue

        ##keep explicit dbt warning lines
        if "[warning]" in lower_line:
            warnings.append(line)
            continue

        #keep common warning-style phrases, but avoid summary counters
        if re.search(r"\bwarning\b", lower_line) and not re.search(r"\bwarn=\d+\b", lower_line):
            warnings.append(line)

    return warnings

#-----------------------------dbt command execution helper-----------------------------
def _run_dbt_command(args: list[str]) -> dict:
    """
    Run a dbt command inside the external dbt project and capture its output.

    Returns:
        Dictionary containing:
        - returncode
        - stdout
        - stderr
        - combined log
        - parsed error lines
        - parsed warning lines
        - success flag
    """
    cmd = [DBT_WRAPPER_PATH] + args

    result = subprocess.run(
        cmd,
        cwd=str(DBT_PROJECT_ROOT),
        capture_output=True,
        text=True,
    )

    combined = result.stdout
    if result.stderr.strip():
        combined += "\n" + result.stderr

    return {
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "combined": combined,
        "success": result.returncode == 0,
        "parsed_errors": _parse_dbt_errors(combined),
        "parsed_warnings": _parse_dbt_warnings(combined),
    }


#-----------------------------metrics helpers-----------------------------

def _record_dbt_metrics_start(command_name: str, select: Optional[str], full_refresh: bool = False):
    """
    Start metrics tracking for a dbt command if a session is active.
    """
    metrics_session = get_metrics_session()
    if not metrics_session:
        return None

    metrics_session.record_tool_execution(command_name)

    if command_name == "run_dbt_compile":
        metrics_session.start_dbt_compile(select=select)
    elif command_name == "run_dbt_build":
        metrics_session.start_dbt_build(select=select)

    metrics_session.record_event(
        "dbt_command_started",
        command=command_name,
        select=select,
        full_refresh=full_refresh,
    )

    return metrics_session

def _record_dbt_metrics_end(
    metrics_session,
    command_name: str,
    success: bool,
    select: Optional[str],
    full_refresh: bool = False,
):
    """
    End metrics tracking for a dbt command if a session is active.
    """
    if not metrics_session:
        return

    if command_name == "run_dbt_compile":
        metrics_session.end_dbt_compile(success=success, select=select)
    elif command_name == "run_dbt_build":
        metrics_session.end_dbt_build(success=success, select=select)

    metrics_session.record_event(
        "dbt_command_finished",
        command=command_name,
        select=select,
        full_refresh=full_refresh,
        success=success,
    )

    
##############################------TOOLS------##############################

#-----------------------------------dbt compile-----------------------------------
@tool
def run_dbt_compile(select: Optional[str] = None) -> str:
    """
    Run `dbt compile`.

    Use this when the agent needs a fast validation step for dbt SQL/Jinja
    without attempting a full build.

    Args:
        select: optional dbt selector to narrow the compile scope

    Returns:
        Status summary, parsed errors, parsed warnings, and full dbt log.
    """
    metrics_session = None

    try:
        # security check: allow dbt execution only on the allowed working branch
        ensure_dbt_changes_allowed()

        args = ["compile"]
        if select:
            args += ["--select", select]

        metrics_session = _record_dbt_metrics_start(
            command_name="run_dbt_compile",
            select=select,
            full_refresh=False,
        )

        out = _run_dbt_command(args)

        _record_dbt_metrics_end(
            metrics_session=metrics_session,
            command_name="run_dbt_compile",
            success=out["success"],
            select=select,
            full_refresh=False,
        )

        status = "SUCCESS" if out["success"] else f"FAILED (rc={out['returncode']})"

        warning_block = ""
        if out["parsed_warnings"]:
            warning_block = "\n\nPARSED WARNINGS:\n" + "\n".join(out["parsed_warnings"])

        error_block = ""
        if out["parsed_errors"]:
            error_block = "\n\nPARSED ERRORS:\n" + "\n".join(out["parsed_errors"])

        return (
            f"[dbt compile] Status: {status}"
            f"{warning_block}"
            f"{error_block}"
            f"\n\n--- FULL LOG ---\n{out['combined']}"
        )

    except Exception as exc:
        _record_dbt_metrics_end(
            metrics_session=metrics_session,
            command_name="run_dbt_compile",
            success=False,
            select=select,
            full_refresh=False,
        )
        return f"Error running dbt compile: {exc}"


#-----------------------------------dbt build-----------------------------------
@tool
def run_dbt_build(select: Optional[str] = None, full_refresh: bool = False) -> str:
    """
    Run `dbt build`.

    Use this when the agent needs to validate a model or a broader part of the
    pipeline against the actual warehouse.

    Args:
        select: optional dbt selector to narrow the build scope
        full_refresh: whether to pass --full-refresh

    Returns:
        Status summary, parsed errors, parsed warnings, and full dbt log.
    """
    metrics_session = None

    try:
        # security check: allow dbt execution only on the allowed working branch
        ensure_dbt_changes_allowed()

        args = ["build"]

        if select:
            args += ["--select", select]

        if full_refresh:
            args.append("--full-refresh")

        metrics_session = _record_dbt_metrics_start(
            command_name="run_dbt_build",
            select=select,
            full_refresh=full_refresh,
        )

        out = _run_dbt_command(args)

        _record_dbt_metrics_end(
            metrics_session=metrics_session,
            command_name="run_dbt_build",
            success=out["success"],
            select=select,
            full_refresh=full_refresh,
        )

        status = "SUCCESS" if out["success"] else f"FAILED (rc={out['returncode']})"

        warning_block = ""
        if out["parsed_warnings"]:
            warning_block = "\n\nPARSED WARNINGS:\n" + "\n".join(out["parsed_warnings"])

        error_block = ""
        if out["parsed_errors"]:
            error_block = "\n\nPARSED ERRORS:\n" + "\n".join(out["parsed_errors"])

        return (
            f"[dbt build] Status: {status}"
            f"{warning_block}"
            f"{error_block}"
            f"\n\n--- FULL LOG ---\n{out['combined']}"
        )

    except Exception as exc:
        _record_dbt_metrics_end(
            metrics_session=metrics_session,
            command_name="run_dbt_build",
            success=False,
            select=select,
            full_refresh=full_refresh,
        )
        return f"Error running dbt build: {exc}"