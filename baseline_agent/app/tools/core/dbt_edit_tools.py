from pathlib import Path
import difflib
import os
from datetime import datetime

from langchain_core.tools import tool
from app.tools.core.dbt_git_guard import ensure_dbt_changes_allowed

##-----------------------------environment setup-----------------------------
from app.config.load_env_vars import load_env_vars
load_env_vars()

#dbt project path from .env
DBT_PROJECT_PATH = os.getenv("DBT_PROJECT_PATH")

if not DBT_PROJECT_PATH:
    raise ValueError("DBT_PROJECT_PATH was not found in environment variables.")

DBT_PROJECT_ROOT = Path(DBT_PROJECT_PATH).resolve()


##-----------------------------allowed edit scope -----------------------------
ALLOWED_DIRS = {
    "models",
    "snapshots",
    "analyses",
}

ALLOWED_SUFFIXES = {
    ".sql",
    ".yml",
    ".yaml",
    ".md",
}

#save backups inside the agent project, not inside the dbt repo.
AGENT_PROJECT_ROOT = Path(__file__).resolve().parents[3]
BACKUP_DIR = AGENT_PROJECT_ROOT / "outputs" / "backups" / "dbt"


##-----------------------------Internal helpers-----------------------------

def _safe_target(relative_path: str) -> Path:
    """
    Resolve a target path safely and ensure it stays inside the dbt project.

    This function is adapted from the multi-agent file editor path-safety helper.
    """
    target = (DBT_PROJECT_ROOT / relative_path).resolve()

    try:
        target.relative_to(DBT_PROJECT_ROOT)
    except ValueError:
        raise ValueError("Path is outside the dbt project.")

    return target


def _is_allowed_edit_file(path: Path) -> bool:
    """
    Return True only for editable dbt files inside approved folders and suffixes
    """
    rel = path.relative_to(DBT_PROJECT_ROOT)

    if len(rel.parts) < 2:
        return False

    if rel.parts[0] not in ALLOWED_DIRS:
        return False

    if path.suffix.lower() not in ALLOWED_SUFFIXES:
        return False

    return True


def _is_allowed_create_path(path: Path) -> bool:
    """
    Return True only for creatable dbt files inside approved folders and suffixes.

    Unlike edit checks, the file may not exist yet, so validation is based on the
    intended relative path only.
    """
    rel = path.relative_to(DBT_PROJECT_ROOT)

    if len(rel.parts) < 2:
        return False

    if rel.parts[0] not in ALLOWED_DIRS:
        return False

    if path.suffix.lower() not in ALLOWED_SUFFIXES:
        return False

    return True



####################################------TOOLS------##############################

#---------------------------preview dbt file change---------------------------
@tool
def preview_dbt_file_change(relative_path: str, new_content: str) -> str:
    """
    Preview a dbt file change without writing anything.

    It returns a unified diff between the current file and the proposed content.
    """
    try:
        target = _safe_target(relative_path)

        if not target.exists():
            return f"Error: file not found: {relative_path}"

        if not target.is_file():
            return f"Error: path is not a file: {relative_path}"

        if not _is_allowed_edit_file(target):
            return f"Error: file is not allowed for editing: {relative_path}"

        old_content = target.read_text(encoding="utf-8", errors="replace")

        diff = difflib.unified_diff(
            old_content.splitlines(),
            new_content.splitlines(),
            fromfile=f"before/{relative_path}",
            tofile=f"after/{relative_path}",
            lineterm="",
        )

        diff_text = "\n".join(diff)

        if not diff_text:
            return f"No changes detected for {relative_path}"

        return diff_text

    except Exception as exc:
        return f"Error previewing dbt file change: {exc}"

#---------------------------apply dbt file change---------------------------
@tool
def apply_dbt_file_change(relative_path: str, new_content: str, approved: bool = False) -> str:
    """
    Apply a dbt file change after explicit approval.

    This tool:
    - requires an explicit approval flag
    - checks branch safety before writing
    - creates a timestamped backup
    - overwrites the target file with the approved content
    """
    if not approved:
        return (
            "Change not applied. Re-run this tool with approved=True only after "
            "human review of the proposed file change."
        )

    try:
        # security check: block writes unless the repo is on the allowed working branch
        ensure_dbt_changes_allowed()

        target = _safe_target(relative_path)

        if not target.exists():
            return f"Error: file not found: {relative_path}"

        if not target.is_file():
            return f"Error: path is not a file: {relative_path}"

        if not _is_allowed_edit_file(target):
            return f"Error: file is not allowed for editing: {relative_path}"

        # save a timestamped backup before overwriting
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = relative_path.replace("/", "__")
        backup_path = BACKUP_DIR / f"{timestamp}__{backup_name}"

        old_content = target.read_text(encoding="utf-8", errors="replace")
        backup_path.write_text(old_content, encoding="utf-8")

        # apply the approved new content
        target.write_text(new_content, encoding="utf-8")

        return (
            f"Applied change to {relative_path}\n"
            f"Backup saved to {backup_path}"
        )

    except Exception as exc:
        return f"Error applying dbt file change: {exc}"
    

#---------------------------preview dbt file creation---------------------------
@tool
def preview_dbt_file_creation(relative_path: str, new_content: str) -> str:
    """
    Preview creation of a new dbt file without writing anything.

    This tool:
    - validates that the target path is inside the dbt project
    - validates that the path is allowed for creation
    - checks whether the file already exists
    - shows the intended parent directory and proposed file content
    """
    try:
        target = _safe_target(relative_path)

        if target.exists():
            return f"Error: file already exists: {relative_path}"

        if not _is_allowed_create_path(target):
            return f"Error: file path is not allowed for creation: {relative_path}"

        parent_rel = target.parent.relative_to(DBT_PROJECT_ROOT)

        lines = [
            "=== DBT FILE CREATION PREVIEW ===",
            f"New file: {relative_path}",
            f"Parent directory: {parent_rel}",
            "Parent directory exists: "
            + ("yes" if target.parent.exists() else "no (will be created)"),
            "",
            "--- FILE CONTENT ---",
            new_content if new_content else "(empty file)",
        ]

        return "\n".join(lines)

    except Exception as exc:
        return f"Error previewing dbt file creation: {exc}"


#---------------------------create dbt file---------------------------
@tool
def create_dbt_file(relative_path: str, new_content: str, approved: bool = False) -> str:
    """
    Create a new dbt file after explicit approval.

    This tool:
    - requires an explicit approval flag
    - checks branch safety before writing
    - allows creation only inside approved dbt folders
    - creates parent directories if they do not exist
    - fails if the file already exists
    """
    if not approved:
        return (
            "File not created. Re-run this tool with approved=True only after "
            "human review of the proposed new file."
        )

    try:
        # security check: block writes unless the repo is on the allowed working branch
        ensure_dbt_changes_allowed()

        target = _safe_target(relative_path)

        if target.exists():
            return f"Error: file already exists: {relative_path}"

        if not _is_allowed_create_path(target):
            return f"Error: file path is not allowed for creation: {relative_path}"

        # create parent folders inside the dbt project if needed
        target.parent.mkdir(parents=True, exist_ok=True)

        # write the new file
        target.write_text(new_content, encoding="utf-8")

        created_dirs_rel = target.parent.relative_to(DBT_PROJECT_ROOT)

        return (
            f"Created new dbt file: {relative_path}\n"
            f"Ensured parent directory exists: {created_dirs_rel}"
        )

    except Exception as exc:
        return f"Error creating dbt file: {exc}"