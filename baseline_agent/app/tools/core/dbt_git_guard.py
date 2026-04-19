from pathlib import Path
import os
import subprocess
from typing import List, Tuple

from langchain_core.tools import tool


##-----------------------------environment setup-----------------------------
from app.config.load_env_vars import load_env_vars
load_env_vars()

# required environment variables
DBT_PROJECT_PATH = os.getenv("DBT_PROJECT_PATH")
DBT_WORKING_BRANCH = os.getenv("DBT_WORKING_BRANCH", "").strip()
DBT_PROTECTED_BRANCHES = os.getenv("DBT_PROTECTED_BRANCHES", "").strip()


###-----------------------------internal helpers-----------------------------
def _get_dbt_project_root() -> Path:
    """
    Return the dbt project root as a Path object.

    Raises:
        ValueError: if DBT_PROJECT_PATH is missing
    """
    if not DBT_PROJECT_PATH:
        raise ValueError("DBT_PROJECT_PATH was not found in environment variables.")

    return Path(DBT_PROJECT_PATH).resolve()


def _parse_protected_branches(raw_value: str) -> List[str]:
    """
    Convert a comma-separated env string into a clean list.

    Example:
        'main,master' -> ['main', 'master']
    """
    if not raw_value:
        return []

    return [item.strip() for item in raw_value.split(",") if item.strip()]


def _run_git_command(args: List[str]) -> subprocess.CompletedProcess:
    """
    Run a git command inside the dbt project folder.

    Returns:
        subprocess.CompletedProcess containing stdout, stderr, and return code
    """
    dbt_root = _get_dbt_project_root()

    return subprocess.run(
        ["git"] + args,
        cwd=str(dbt_root),
        capture_output=True,
        text=True,
    )


def _dbt_repo_exists() -> bool:
    """
    Check whether the configured dbt project path exists locally.
    """
    try:
        return _get_dbt_project_root().exists()
    except ValueError:
        return False


def _is_git_repo() -> bool:
    """
    Return True when the configured dbt project path is a Git repository
    """
    if not _dbt_repo_exists():
        return False

    result = _run_git_command(["rev-parse", "--is-inside-work-tree"])
    return result.returncode == 0 and result.stdout.strip().lower() == "true"


def _get_current_branch() -> str:
    """
    Return the current Git branch for the dbt repository.

    Raises:
        ValueError: if the path is missing, not a repo, or branch lookup fails
    """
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
    """
    Return True when the current branch is listed as protected.
    """
    protected = _parse_protected_branches(DBT_PROTECTED_BRANCHES)
    return branch_name in protected


def _is_expected_working_branch(branch_name: str) -> bool:
    """
    Return True when the current branch matches DBT_WORKING_BRANCH

    This enforces the baseline safety policy:
    dbt changes are allowed only on the configured working branch.
    """
    if not DBT_WORKING_BRANCH:
        raise ValueError("DBT_WORKING_BRANCH was not found in environment variables.")

    return branch_name == DBT_WORKING_BRANCH


def _evaluate_dbt_change_permission() -> Tuple[bool, str]:
    """
    Evaluate whether dbt changes and execution should be allowed.

    Returns:
        Tuple of:
        - allowed: bool
        - message: explanatory status message
    """
    try:
        dbt_root = _get_dbt_project_root()
    except ValueError as exc:
        return False, str(exc)

    if not dbt_root.exists():
        return False, f"DBT project path does not exist: {dbt_root}"

    if not _is_git_repo():
        return False, f"DBT project path is not a Git repository: {dbt_root}"

    if not DBT_WORKING_BRANCH:
        return False, "DBT_WORKING_BRANCH was not found in environment variables."

    try:
        current_branch = _get_current_branch()
    except ValueError as exc:
        return False, str(exc)

    if _is_protected_branch(current_branch):
        return (
            False,
            f"Current dbt branch '{current_branch}' is protected. "
            f"Switch to '{DBT_WORKING_BRANCH}' before applying dbt changes."
        )

    if not _is_expected_working_branch(current_branch):
        return (
            False,
            f"Current dbt branch '{current_branch}' does not match "
            f"DBT_WORKING_BRANCH='{DBT_WORKING_BRANCH}'."
        )

    return True, f"dbt changes are allowed on branch '{current_branch}'."



#----------------------------helper-----------------------------
def ensure_dbt_changes_allowed() -> None:
    """
    Raise an exception when dbt project changes/execution are not allowed.
    """
    allowed, message = _evaluate_dbt_change_permission()
    if not allowed:
        raise PermissionError(message)

###############################------TOOLS------##############################

#=---------------------------git status---------------------------
@tool
def get_dbt_git_status() -> str:
    """
    Return the Git safety status of the external dbt project.

    This checks:
    - whether the dbt project path exists
    - whether it is a Git repo
    - the current branch
    - whether the current branch is protected
    - whether it matches the configured working branch
    """
    try:
        dbt_root = _get_dbt_project_root()
    except ValueError as exc:
        return f"DBT Git status check failed: {exc}"

    if not dbt_root.exists():
        return f"DBT Git status check failed: project path does not exist: {dbt_root}"

    if not _is_git_repo():
        return (
            f"DBT Git status check failed: path exists but is not a Git repository: {dbt_root}"
        )

    if not DBT_WORKING_BRANCH:
        return "DBT Git status check failed: DBT_WORKING_BRANCH was not found in environment variables."

    try:
        current_branch = _get_current_branch()
    except ValueError as exc:
        return f"DBT Git status check failed: {exc}"

    protected = _is_protected_branch(current_branch)
    expected = current_branch == DBT_WORKING_BRANCH

    lines = [
        "=== DBT GIT STATUS ===",
        f"Project path: {dbt_root}",
        f"Current branch: {current_branch}",
        f"Configured working branch: {DBT_WORKING_BRANCH}",
        f"Protected branches: {DBT_PROTECTED_BRANCHES or '(not set)'}",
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

#---------------------------change permission check---------------------------
@tool
def can_apply_dbt_changes() -> str:
    """
    Return whether dbt file changes should be allowed on the current branch.

    Policy:
    - block if the dbt repo is missing
    - block if not a Git repo
    - block if DBT_WORKING_BRANCH is missing
    - block if on a protected branch
    - block if branch does not match DBT_WORKING_BRANCH
    """
    allowed, message = _evaluate_dbt_change_permission()
    return f"YES - {message}" if allowed else f"NO - {message}"