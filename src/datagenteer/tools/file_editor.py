import os
from typing import List

from langchain_core.tools import tool

from datagenteer.config.settings import settings


def _models_dir() -> str:
    return str(settings.models_dir)


def _safe_path(relative_path: str) -> str:
    models_dir = _models_dir()
    full = os.path.normpath(os.path.join(models_dir, relative_path))
    if not full.startswith(os.path.normpath(models_dir)):
        raise ValueError(f"Path traversal detected: {relative_path!r}")
    return full


@tool
def list_sql_files(subpath: str = "") -> str:
    """List all .sql, .yml, and .yaml files under the dbt models/ directory,
    optionally filtered by a sub-directory (e.g. 'normalized/gold/star').

    Returns a newline-separated list of relative paths from the models/ root.
    """
    models_dir = _models_dir()
    base = os.path.join(models_dir, subpath) if subpath else models_dir
    if not os.path.isdir(base):
        return f"Directory not found: models/{subpath}"

    found: List[str] = []
    for root, _, files in os.walk(base):
        for fname in files:
            if fname.endswith(".sql") or fname.endswith(".yml") or fname.endswith(".yaml"):
                rel = os.path.relpath(os.path.join(root, fname), models_dir)
                found.append(rel.replace("\\", "/"))

    if not found:
        return "No .sql, .yml, or .yaml files found."
    return "\n".join(sorted(found))


@tool
def read_sql_file(relative_path: str) -> str:
    """Read the contents of a dbt SQL model file.

    Args:
        relative_path: Path relative to the dbt models/ directory
                       e.g. 'normalized/gold/star/g_fct_sales.sql'

    Returns:
        The file contents as a string, or an error message.
    """
    try:
        full = _safe_path(relative_path)
        if not os.path.isfile(full):
            return f"File not found: models/{relative_path}"
        with open(full, "r", encoding="utf-8") as fh:
            return fh.read()
    except Exception as exc:
        return f"Error reading file: {exc}"


@tool
def write_sql_file(relative_path: str, content: str) -> str:
    """Write (overwrite) a dbt SQL model file with new content.

    Args:
        relative_path: Path relative to the dbt models/ directory
                       e.g. 'normalized/gold/star/g_fct_sales.sql'
        content:       Complete new file content including any dbt config blocks.

    Returns:
        Confirmation string or error message.
    """
    try:
        if not content or not content.strip():
            return "Error: refusing to write empty content to models/ — this would destroy the model file."
        full = _safe_path(relative_path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(content)
        print(f"\033[93m[FILE_EDITOR] Written: models/{relative_path}\033[0m")
        return f"Successfully wrote models/{relative_path}"
    except Exception as exc:
        return f"Error writing file: {exc}"
