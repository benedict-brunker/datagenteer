from pathlib import Path
from typing import Dict, List
import re

import yaml
from langchain_core.tools import tool

from datagenteer.config.settings import settings


def _models_dir() -> Path:
    return settings.models_dir


def _build_dbt_model_registry() -> Dict[str, dict]:
    models_dir = _models_dir()
    registry: Dict[str, dict] = {}
    if not models_dir.exists():
        return registry

    for file_path in models_dir.rglob("*.sql"):
        rel_path = file_path.relative_to(models_dir).as_posix()
        model_name = file_path.stem
        try:
            content = file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            content = file_path.read_text(encoding="utf-8", errors="replace")

        refs = re.findall(r"\{\{\s*ref\(['\"](\w+)['\"]\)\s*\}\}", content)
        sources = re.findall(
            r"\{\{\s*source\(['\"](\w+)['\"],\s*['\"](\w+)['\"]\)\s*\}\}", content
        )
        config_match = re.search(r"\{\{\s*config\((.*?)\)\s*\}\}", content, re.DOTALL)
        config_text = config_match.group(1).strip() if config_match else ""

        rel_lower = rel_path.lower()
        layer = "unknown"
        if "bronze" in rel_lower:
            layer = "bronze"
        elif "silver" in rel_lower:
            layer = "silver"
        elif "gold" in rel_lower:
            layer = "gold"

        registry[model_name] = {
            "path": rel_path,
            "layer": layer,
            "refs": refs,
            "sources": [{"source": s[0], "table": s[1]} for s in sources],
            "config": config_text,
        }

    return registry


def _load_dbt_sources() -> dict:
    sources_path = _models_dir() / "sources.yml"
    if not sources_path.exists():
        return {}
    with sources_path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@tool
def get_dbt_model_context(model_name: str = "") -> str:
    """Return dbt model context.

    If model_name is provided:
    - return detailed metadata for that model
    - include path, inferred layer, refs, sources, and downstream dependents

    If model_name is empty:
    - return a grouped summary of all SQL models by layer
    """
    registry = _build_dbt_model_registry()
    if not registry:
        return "No dbt SQL models were found."

    if model_name:
        if model_name not in registry:
            available = ", ".join(sorted(registry.keys()))
            return f"Model '{model_name}' not found. Available models: {available}"
        info = registry[model_name]
        downstream = [name for name, meta in registry.items() if model_name in meta["refs"]]
        lines = [
            f"=== MODEL: {model_name} ===",
            f"Path: models/{info['path']}",
            f"Layer: {info['layer']}",
            f"Config: {info['config'] or '(default)'}",
            f"Upstream refs: {', '.join(info['refs']) or 'none'}",
            f"Sources: {', '.join(s['source'] + '.' + s['table'] for s in info['sources']) or 'none'}",
            f"Downstream dependents: {', '.join(downstream) or 'none'}",
        ]
        return "\n".join(lines)

    grouped: Dict[str, List[str]] = {"bronze": [], "silver": [], "gold": [], "unknown": []}
    for name, meta in sorted(registry.items()):
        grouped[meta["layer"]].append(f"  - {name} ({meta['path']})")

    sections = []
    for layer in ["bronze", "silver", "gold", "unknown"]:
        if grouped[layer]:
            sections.append(f"=== {layer.upper()} MODELS ===\n" + "\n".join(grouped[layer]))

    return "\n\n".join(sections)


@tool
def get_dbt_source_context(source_name: str = "") -> str:
    """Return source configuration from models/sources.yml.

    If source_name is provided:
    - return only that source

    If source_name is empty:
    - return all configured sources
    """
    data = _load_dbt_sources()
    if not data or "sources" not in data:
        return "No sources.yml file was found, or it is empty."

    results = []
    for src in data["sources"]:
        if source_name and src["name"] != source_name:
            continue
        lines = [
            f"=== SOURCE: {src['name']} ===",
            f"Schema: {src.get('schema', '(not set)')}",
            f"Description: {src.get('description', '')}",
            "Tables:",
        ]
        for table in src.get("tables", []):
            lines.append(
                f"  - {table['name']} (identifier: {table.get('identifier', table['name'])})"
            )
        results.append("\n".join(lines))

    if not results:
        return f"Source '{source_name}' was not found."
    return "\n\n".join(results)
