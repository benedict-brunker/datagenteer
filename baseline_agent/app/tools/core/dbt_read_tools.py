from pathlib import Path
from typing import List, Optional

import os
from langchain_core.tools import tool

##-----------------------------environment setup-----------------------------
from app.config.load_env_vars import load_env_vars
load_env_vars()

#dbt project path
DBT_PROJECT_PATH = os.getenv("DBT_PROJECT_PATH")

if not DBT_PROJECT_PATH:
    raise ValueError("DBT_PROJECT_PATH was not found in environment variables.")

DBT_PROJECT_ROOT = Path(DBT_PROJECT_PATH).resolve()

##-----------------------------allowed read scope -----------------------------
ALLOWED_DIRS = {
    "models",
    "macros",
    "snapshots",
    "tests",
    "analyses",
    "seeds",
}

ALLOWED_ROOT_FILES = {
    "dbt_project.yml",
    "packages.yml",
}

ALLOWED_SUFFIXES = {
    ".sql",
    ".yml",
    ".yaml",
    ".csv",
    ".md",
}

##-----------------------------Internal helpers-----------------------------
def _is_allowed_file(path: Path) -> bool:
    """
    Return True only for dbt-related files that the agent is allowed to read.
    This keeps file access read-only and limited to the approved dbt project
    locations.
    """
    rel = path.relative_to(DBT_PROJECT_ROOT)

    #allow selected root-level dbt configuration files
    if rel.parent == Path(".") and rel.name in ALLOWED_ROOT_FILES:
        return True
    
    #allow files inside approved folders with approved suffixes
    if len(rel.parts) >= 2 and rel.parts[0] in ALLOWED_DIRS and path.suffix.lower() in ALLOWED_SUFFIXES:
        return True

    return False


def _collect_allowed_files() -> List[Path]:
    """
    Collect all readable dbt project files under the allowed scope.
    """
    files: List[Path] = []

    for name in ALLOWED_ROOT_FILES:
        candidate = DBT_PROJECT_ROOT / name
        if candidate.exists():
            files.append(candidate)

    for folder in ALLOWED_DIRS:
        folder_path = DBT_PROJECT_ROOT / folder
        if not folder_path.exists():
            continue

        for path in folder_path.rglob("*"):
            if path.is_file() and _is_allowed_file(path):
                files.append(path)

    return sorted(files)


##############################------TOOLS------##############################

#---------------------------dbt project file map---------------------------
@tool
def dbt_repo_map(filter_text: Optional[str] = None) -> str:
    """
    List the dbt project files the agent is allowed to inspect.

    Args:
        filter_text: optional text filter applied to relative file paths

    Returns:
        Readable file map of matching dbt project files.
    """
    files = _collect_allowed_files()

    if filter_text:
        filter_text = filter_text.lower().strip()
        files = [f for f in files if filter_text in str(f.relative_to(DBT_PROJECT_ROOT)).lower()]

    if not files:
        return "No matching dbt project files were found."

    lines = ["=== DBT PROJECT FILE MAP ==="]
    for f in files:
        lines.append(str(f.relative_to(DBT_PROJECT_ROOT)))

    return "\n".join(lines)

#---------------------------read one dbt file---------------------------
@tool
def read_dbt_file(relative_path: str, max_chars: int = 8000) -> str:
    """
    Read one allowed dbt project file by relative path

    Example inputs:
    - dbt_project.yml
    - models/normalized/silver/s_fct_sales.sql

    Args:
        relative_path: path relative to the dbt project root
        max_chars: maximum number of characters to return before truncation

    Returns:
        File contents with a small header showing the relative path
    """
    if not relative_path or not relative_path.strip():
        return "Error: relative_path is required."

    target = (DBT_PROJECT_ROOT / relative_path).resolve()

    try:
        target.relative_to(DBT_PROJECT_ROOT)
    except ValueError:
        return "Error: path is outside the dbt project root."

    if not target.exists():
        return f"Error: file not found: {relative_path}"

    if not target.is_file():
        return f"Error: path is not a file: {relative_path}"

    if not _is_allowed_file(target):
        return f"Error: file is not allowed for reading: {relative_path}"

    try:
        content = target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        content = target.read_text(encoding="utf-8", errors="replace")

    rel = str(target.relative_to(DBT_PROJECT_ROOT))

    if len(content) > max_chars:
        content = content[:max_chars] + "\n\n[TRUNCATED]"

    return f"=== FILE: {rel} ===\n{content}"