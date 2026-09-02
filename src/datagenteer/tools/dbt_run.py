from pathlib import Path
from typing import Optional
import re
import subprocess

from langchain_core.tools import tool

from datagenteer.config.settings import settings
from datagenteer.tools.dbt_git_guard import ensure_dbt_changes_allowed
from datagenteer.metrics.baseline import get_metrics_session


def _project_root() -> Path:
    return settings.dbt_project_dir


def _parse_dbt_errors(log_text: str) -> list[str]:
    errors = []
    for raw_line in log_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lower_line = line.lower()
        if re.search(r"\bpass=\d+\b", lower_line) and re.search(r"\berror=\d+\b", lower_line):
            continue
        if re.search(r"\b(compilation error|database error|runtime error)\b", lower_line):
            errors.append(line)
            continue
        if re.search(r"\b(encountered an error|failed with)\b", lower_line):
            errors.append(line)
            continue
        if re.search(r"\berror\b", lower_line) and not re.search(r"\berror=\d+\b", lower_line):
            errors.append(line)
    return errors


def _parse_dbt_warnings(log_text: str) -> list[str]:
    warnings = []
    for raw_line in log_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lower_line = line.lower()
        if re.search(r"\bpass=\d+\b", lower_line) and re.search(r"\bwarn=\d+\b", lower_line):
            continue
        if "[warning]" in lower_line:
            warnings.append(line)
            continue
        if re.search(r"\bwarning\b", lower_line) and not re.search(r"\bwarn=\d+\b", lower_line):
            warnings.append(line)
    return warnings


def _run_dbt_command(args: list[str]) -> dict:
    cmd = [settings.dbt_wrapper] + args
    result = subprocess.run(
        cmd,
        cwd=str(_project_root()),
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


def _record_start(command_name: str, select: Optional[str], full_refresh: bool = False):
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


def _record_end(metrics_session, command_name: str, success: bool, select: Optional[str], full_refresh: bool = False):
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


@tool
def run_dbt_compile(select: Optional[str] = None) -> str:
    """Run `dbt compile`.

    Use this when the agent needs a fast validation step for dbt SQL/Jinja
    without attempting a full build.

    Args:
        select: optional dbt selector to narrow the compile scope

    Returns:
        Status summary, parsed errors, parsed warnings, and full dbt log.
    """
    metrics_session = None
    try:
        ensure_dbt_changes_allowed()
        args = ["compile"]
        if select:
            args += ["--select", select]
        metrics_session = _record_start("run_dbt_compile", select=select)
        out = _run_dbt_command(args)
        _record_end(metrics_session, "run_dbt_compile", out["success"], select)

        status = "SUCCESS" if out["success"] else f"FAILED (rc={out['returncode']})"
        warning_block = ("\n\nPARSED WARNINGS:\n" + "\n".join(out["parsed_warnings"])) if out["parsed_warnings"] else ""
        error_block = ("\n\nPARSED ERRORS:\n" + "\n".join(out["parsed_errors"])) if out["parsed_errors"] else ""
        return f"[dbt compile] Status: {status}{warning_block}{error_block}\n\n--- FULL LOG ---\n{out['combined']}"
    except Exception as exc:
        _record_end(metrics_session, "run_dbt_compile", False, select)
        return f"Error running dbt compile: {exc}"


@tool
def run_dbt_build(select: Optional[str] = None, full_refresh: bool = False) -> str:
    """Run `dbt build`.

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
        ensure_dbt_changes_allowed()
        args = ["build"]
        if select:
            args += ["--select", select]
        if full_refresh:
            args.append("--full-refresh")
        metrics_session = _record_start("run_dbt_build", select=select, full_refresh=full_refresh)
        out = _run_dbt_command(args)
        _record_end(metrics_session, "run_dbt_build", out["success"], select, full_refresh)

        status = "SUCCESS" if out["success"] else f"FAILED (rc={out['returncode']})"
        warning_block = ("\n\nPARSED WARNINGS:\n" + "\n".join(out["parsed_warnings"])) if out["parsed_warnings"] else ""
        error_block = ("\n\nPARSED ERRORS:\n" + "\n".join(out["parsed_errors"])) if out["parsed_errors"] else ""
        return f"[dbt build] Status: {status}{warning_block}{error_block}\n\n--- FULL LOG ---\n{out['combined']}"
    except Exception as exc:
        _record_end(metrics_session, "run_dbt_build", False, select, full_refresh)
        return f"Error running dbt build: {exc}"
