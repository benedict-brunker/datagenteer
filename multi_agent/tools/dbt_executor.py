import os
import re
import shutil
import subprocess
import sys
from typing import Optional
from langchain_core.tools import tool

from multi_agent.config import DBT_PROJECT_DIR

# Resolve the dbt executable from the active venv so subprocess inherits the
# correct binary on Windows regardless of PATH.
_DBT_PATH = shutil.which("dbt") or os.path.join(os.path.dirname(sys.executable), "dbt")


def _run_dbt(args: list[str]) -> dict:
    """Internal helper: run a dbt sub-command and capture output."""
    cmd = [_DBT_PATH] + args
    try:
        result = subprocess.run(
            cmd,
            cwd=DBT_PROJECT_DIR,
            capture_output=True,
            text=True,
            timeout=300,
        )
    except subprocess.TimeoutExpired:
        return {
            "returncode": -1,
            "stdout": "",
            "stderr": f"dbt command timed out after 300 seconds: {' '.join(cmd)}",
            "combined": f"TIMEOUT: dbt command did not complete within 300 seconds.",
            "parsed_errors": ["TIMEOUT: dbt command timed out after 300 seconds"],
            "success": False,
        }
    combined = result.stdout + ("\n" + result.stderr if result.stderr.strip() else "")
    parsed_errors = _parse_errors(combined)
    return {
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "combined": combined,
        "parsed_errors": parsed_errors,
        "success": result.returncode == 0,
    }


def _parse_errors(log_text: str) -> list[str]:
    """Extract actionable error lines from dbt output."""
    errors = []
    for line in log_text.splitlines():
        # dbt error patterns: "Compilation Error", "Database Error", "ERROR"
        if re.search(r"(Compilation Error|Database Error|ERROR\b)", line, re.IGNORECASE):
            errors.append(line.strip())
    return errors


@tool
def run_dbt_build(select: Optional[str] = None, full_refresh: bool = False) -> str:
    """Run `dbt build` inside retail_dbt_agentic/ and return the full log plus a
    structured summary of any errors.

    Args:
        select: Optional node selector (e.g. 'normalized.gold.star' or 'g_fct_sales').
                Omit to build everything.
        full_refresh: If True, passes --full-refresh flag (re-creates tables from scratch).

    Returns:
        A string containing returncode, parsed errors, and full combined log.
    """
    args = ["build"]
    if select:
        args += ["--select", select]
    if full_refresh:
        args.append("--full-refresh")

    print(f"\033[96m[DBT_EXECUTOR] Running: dbt {' '.join(args)}\033[0m")
    out = _run_dbt(args)

    status = "SUCCESS" if out["success"] else f"FAILED (rc={out['returncode']})"
    error_block = ""
    if out["parsed_errors"]:
        error_block = "\n\nPARSED ERRORS:\n" + "\n".join(out["parsed_errors"])

    summary = (
        f"[dbt build] Status: {status}{error_block}\n\n"
        f"--- FULL LOG ---\n{out['combined']}"
    )
    return summary


@tool
def run_dbt_compile(select: Optional[str] = None) -> str:
    """Run `dbt compile` — compiles Jinja/SQL without touching the database.
    Fast syntax check before committing file changes.

    Args:
        select: Optional node selector to narrow the compile scope.

    Returns:
        Compilation status string with any errors.
    """
    args = ["compile"]
    if select:
        args += ["--select", select]

    print(f"\033[96m[DBT_EXECUTOR] Running: dbt {' '.join(args)}\033[0m")
    out = _run_dbt(args)

    status = "SUCCESS" if out["success"] else f"FAILED (rc={out['returncode']})"
    error_block = ""
    if out["parsed_errors"]:
        error_block = "\n\nPARSED ERRORS:\n" + "\n".join(out["parsed_errors"])

    return f"[dbt compile] Status: {status}{error_block}\n\n--- FULL LOG ---\n{out['combined']}"
