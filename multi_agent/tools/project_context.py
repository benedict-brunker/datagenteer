import os
import re
import yaml
from langchain_core.tools import tool

DBT_PROJECT_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "retail_dbt_agentic",
)
MODELS_DIR = os.path.join(DBT_PROJECT_DIR, "models")


def _build_model_registry():
    """Scan all .sql files and extract model names, paths, refs, sources, and config."""
    registry = {}
    for root, _, files in os.walk(MODELS_DIR):
        for fname in files:
            if not fname.endswith(".sql"):
                continue
            full_path = os.path.join(root, fname)
            rel_path = os.path.relpath(full_path, MODELS_DIR).replace("\\", "/")
            model_name = fname.replace(".sql", "")

            with open(full_path, "r", encoding="utf-8") as f:
                content = f.read()

            refs = re.findall(r"\{\{\s*ref\(['\"](\w+)['\"]\)\s*\}\}", content)
            sources = re.findall(r"\{\{\s*source\(['\"](\w+)['\"],\s*['\"](\w+)['\"]\)\s*\}\}", content)

            config_match = re.search(r"\{\{\s*config\((.*?)\)\s*\}\}", content, re.DOTALL)
            config_str = config_match.group(1).strip() if config_match else ""

            layer = "unknown"
            if "bronze" in rel_path:
                layer = "bronze"
            elif "silver" in rel_path:
                layer = "silver"
            elif "gold" in rel_path:
                layer = "gold"

            registry[model_name] = {
                "path": rel_path,
                "layer": layer,
                "refs": refs,
                "sources": [{"source": s[0], "table": s[1]} for s in sources],
                "config": config_str,
            }
    return registry


def _load_sources():
    """Load and parse sources.yml."""
    sources_path = os.path.join(MODELS_DIR, "sources.yml")
    if not os.path.exists(sources_path):
        return {}
    with open(sources_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


@tool
def get_project_context(model_name: str = "") -> str:
    """Get dbt project context: model dependencies, sources, and lineage.

    Args:
        model_name: Optional. If provided, returns detailed info about this model
                    and its upstream/downstream dependencies. If empty, returns
                    a summary of all models grouped by layer.
    """
    registry = _build_model_registry()

    if model_name:
        if model_name not in registry:
            return f"Model '{model_name}' not found. Available: {', '.join(sorted(registry.keys()))}"

        info = registry[model_name]
        lines = [
            f"=== MODEL: {model_name} ===",
            f"Path: models/{info['path']}",
            f"Layer: {info['layer']}",
            f"Config: {info['config'] or '(default)'}",
            f"References (upstream): {', '.join(info['refs']) or 'none (reads from source)'}",
            f"Sources: {', '.join(s['source'] + '.' + s['table'] for s in info['sources']) or 'none (uses ref)'}",
        ]

        downstream = [name for name, meta in registry.items() if model_name in meta["refs"]]
        lines.append(f"Downstream dependents: {', '.join(downstream) or 'none (terminal model)'}")

        lines.append("\n--- LINEAGE CHAIN ---")
        current = model_name
        chain = [current]
        visited = set()
        while current in registry and registry[current]["refs"] and current not in visited:
            visited.add(current)
            upstream = registry[current]["refs"][0]
            chain.insert(0, upstream)
            current = upstream
        lines.append(" -> ".join(chain))

        return "\n".join(lines)

    layers = {"bronze": [], "silver": [], "gold": [], "unknown": []}
    for name, meta in sorted(registry.items()):
        layers[meta["layer"]].append(f"  {name} ({meta['path']})")

    sections = []
    for layer_name in ["bronze", "silver", "gold", "unknown"]:
        if layers[layer_name]:
            sections.append(f"=== {layer_name.upper()} LAYER ===\n" + "\n".join(layers[layer_name]))

    return "\n\n".join(sections)


@tool
def get_source_config(source_name: str = "") -> str:
    """Get source configuration from sources.yml.

    Args:
        source_name: Optional. If provided, returns config for that specific source.
                     If empty, returns all source configurations.
    """
    sources_data = _load_sources()
    if not sources_data or "sources" not in sources_data:
        return "No sources.yml found or empty."

    results = []
    for src in sources_data["sources"]:
        if source_name and src["name"] != source_name:
            continue
        lines = [
            f"=== SOURCE: {src['name']} ===",
            f"Schema: {src.get('schema', '(not set)')}",
            f"Description: {src.get('description', '')}",
            "Tables:",
        ]
        for table in src.get("tables", []):
            cols = table.get("columns", [])
            col_names = [c["name"] for c in cols] if cols else ["(columns not listed)"]
            lines.append(f"  - {table['name']} (identifier: {table.get('identifier', table['name'])})")
            lines.append(f"    Columns: {', '.join(col_names)}")
        results.append("\n".join(lines))

    return "\n\n".join(results) if results else f"Source '{source_name}' not found."
