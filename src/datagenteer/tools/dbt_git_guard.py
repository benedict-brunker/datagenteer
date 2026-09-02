from pathlib import Path
import subprocess
from typing import List, Tuple

from langchain_core.tools import tool

from datagenteer.config.settings import settings


def _get_dbt_project_root() -> Path:
    return settings.dbt_project_dir


def _run_git_command(args: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git"] + args,
        cwd=str(_get_dbt_project_root()),
        capture_output=True,
        text=True,
    )


def _dbt_repo_exists() -> bool:
    return _get_dbt_project_root().exists()


def _is_git_repo() -> bool:
    if not _dbt_repo_exists():
        return False
    result = _run_git_command(["rev-parse", "--is-inside-work-tree"])
    return result.returncode == 0 and result.stdout.strip().lower() == "true"


def _get_current_branch() -> str:
    if not _dbt_repo_exists():
        raise ValueError("DBT project path does not exist.")
    if not _is_git_repo():
        raise ValueError("DBT project path is not a Git repository.")
    result = _run_git_command(["branch", "--show-current"])
    if result.returncode != 0:
        stderr = result.stderr.strip() or "unknown git error"
        raise ValueError(f"Could not determine current dbt Git branch: {stderr}")
    branch = result.stdout.strip()
    if not branch:
        raise ValueError("Current dbt Git branch is empty or detached.")
    return branch


def _is_protected_branch(branch_name: str) -> bool:
    return branch_name in settings.protected_branches


def _is_expected_working_branch(branch_name: str) -> bool:
    if not settings.working_branch:
        raise ValueError("DBT_WORKING_BRANCH was not found in environment variables.")
    return branch_name == settings.working_branch


def _evaluate_dbt_change_permission() -> Tuple[bool, str]:
    dbt_root = _get_dbt_project_root()
    if not dbt_root.exists():
        return False, f"DBT project path does not exist: {dbt_root}"
    if not _is_git_repo():
        return False, f"DBT project path is not a Git repository: {dbt_root}"
    if not settings.working_branch:
        return False, "DBT_WORKING_BRANCH was not found in environment variables."
    try:
        current_branch = _get_current_branch()
    except ValueError as exc:
        return False, str(exc)
    if _is_protected_branch(current_branch):
        return (
            False,
            f"Current dbt branch '{current_branch}' is protected. "
            f"Switch to '{settings.working_branch}' before applying dbt changes.",
        )
    if not _is_expected_working_branch(current_branch):
        return (
            False,
            f"Current dbt branch '{current_branch}' does not match "
            f"DBT_WORKING_BRANCH='{settings.working_branch}'.",
        )
    return True, f"dbt changes are allowed on branch '{current_branch}'."


def ensure_dbt_changes_allowed() -> None:
    allowed, message = _evaluate_dbt_change_permission()
    if not allowed:
        raise PermissionError(message)


@tool
def get_dbt_git_status() -> str:
    """Return the Git safety status of the external dbt project.

    This checks:
    - whether the dbt project path exists
    - whether it is a Git repo
    - the current branch
    - whether the current branch is protected
    - whether it matches the configured working branch
    """
    dbt_root = _get_dbt_project_root()
    if not dbt_root.exists():
        return f"DBT Git status check failed: project path does not exist: {dbt_root}"
    if not _is_git_repo():
        return f"DBT Git status check failed: path exists but is not a Git repository: {dbt_root}"
    if not settings.working_branch:
        return "DBT Git status check failed: DBT_WORKING_BRANCH was not found in environment variables."
    try:
        current_branch = _get_current_branch()
    except ValueError as exc:
        return f"DBT Git status check failed: {exc}"

    protected = _is_protected_branch(current_branch)
    expected = current_branch == settings.working_branch
    protected_str = ", ".join(settings.protected_branches) or "(not set)"

    lines = [
        "=== DBT GIT STATUS ===",
        f"Project path: {dbt_root}",
        f"Current branch: {current_branch}",
        f"Configured working branch: {settings.working_branch}",
        f"Protected branches: {protected_str}",
        f"Is protected branch: {'yes' if protected else 'no'}",
        f"Matches configured working branch: {'yes' if expected else 'no'}",
    ]
    if protected:
        lines.append("Status: BLOCKED - current branch is protected.")
    elif not expected:
        lines.append("Status: BLOCKED - current branch does not match DBT_WORKING_BRANCH.")
    else:
        lines.append("Status: OK - current branch is valid for agent work.")

    return "\n".join(lines)


@tool
def can_apply_dbt_changes() -> str:
    """Return whether dbt file changes should be allowed on the current branch.

    Policy:
    - block if the dbt repo is missing
    - block if not a Git repo
    - block if DBT_WORKING_BRANCH is missing
    - block if on a protected branch
    - block if branch does not match DBT_WORKING_BRANCH
    """
    allowed, message = _evaluate_dbt_change_permission()
    return f"YES - {message}" if allowed else f"NO - {message}"
