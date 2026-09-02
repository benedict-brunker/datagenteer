from pathlib import Path
from typing import List, Optional

from langchain_core.tools import tool

from datagenteer.config.settings import settings

ALLOWED_DIRS = {"models", "macros", "snapshots", "tests", "analyses", "seeds"}
ALLOWED_ROOT_FILES = {"dbt_project.yml", "packages.yml"}
ALLOWED_SUFFIXES = {".sql", ".yml", ".yaml", ".csv", ".md"}


def _project_root() -> Path:
    return settings.dbt_project_dir


def _is_allowed_file(path: Path) -> bool:
    root = _project_root()
    rel = path.relative_to(root)
    if rel.parent == Path(".") and rel.name in ALLOWED_ROOT_FILES:
        return True
    if len(rel.parts) >= 2 and rel.parts[0] in ALLOWED_DIRS and path.suffix.lower() in ALLOWED_SUFFIXES:
        return True
    return False


def _collect_allowed_files() -> List[Path]:
    root = _project_root()
    files: List[Path] = []
    for name in ALLOWED_ROOT_FILES:
        candidate = root / name
        if candidate.exists():
            files.append(candidate)
    for folder in ALLOWED_DIRS:
        folder_path = root / folder
        if not folder_path.exists():
            continue
        for path in folder_path.rglob("*"):
            if path.is_file() and _is_allowed_file(path):
                files.append(path)
    return sorted(files)


@tool
def dbt_repo_map(filter_text: Optional[str] = None) -> str:
    """List the dbt project files the agent is allowed to inspect.

    Args:
        filter_text: optional text filter applied to relative file paths

    Returns:
        Readable file map of matching dbt project files.
    """
    root = _project_root()
    files = _collect_allowed_files()

    if filter_text:
        filter_text = filter_text.lower().strip()
        files = [f for f in files if filter_text in str(f.relative_to(root)).lower()]

    if not files:
        return "No matching dbt project files were found."

    lines = ["=== DBT PROJECT FILE MAP ==="]
    for f in files:
        lines.append(str(f.relative_to(root)))
    return "\n".join(lines)


@tool
def read_dbt_file(relative_path: str, max_chars: int = 8000) -> str:
    """Read one allowed dbt project file by relative path.

    Example inputs:
    - dbt_project.yml
    - models/normalized/silver/s_fct_sales.sql

    Args:
        relative_path: path relative to the dbt project root
        max_chars: maximum number of characters to return before truncation

    Returns:
        File contents with a small header showing the relative path.
    """
    if not relative_path or not relative_path.strip():
        return "Error: relative_path is required."

    root = _project_root()
    target = (root / relative_path).resolve()

    try:
        target.relative_to(root)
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

    rel = str(target.relative_to(root))
    if len(content) > max_chars:
        content = content[:max_chars] + "\n\n[TRUNCATED]"
    return f"=== FILE: {rel} ===\n{content}"
