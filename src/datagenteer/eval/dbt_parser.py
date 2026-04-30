"""
Parse dbt model .sql files to extract config block metadata.

Used by checks that evaluate the dbt project definition itself, not just the
postgres output.  Requires --dbt-project-path to point to the participant's
experiment branch (already checked out locally).

ModelInfo is keyed by (pipeline, layer, postgres_name) so that the same
postgres relation name in different pipelines or layers does not collide.
"""

from __future__ import annotations
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class ModelInfo:
    file_path: Path
    model_name: str               # filename stem without .sql
    postgres_name: str            # alias if set, else model_name
    pipeline: str                 # 'd' or 'n'
    layer: str                    # 'bronze', 'silver', 'gold'
    sublayer: Optional[str]       # 'star', 'mart', or None
    unique_key: Optional[str | list[str]] = None
    materialized: Optional[str] = None
    raw_config: dict = field(default_factory=dict)


# Matches {{ config(...) }} or {{- config(...) -}} across newlines.
_CONFIG_RE = re.compile(
    r'\{\{-?\s*config\s*\((.+?)\)\s*-?\}\}',
    re.DOTALL | re.IGNORECASE,
)

# Matches key = <value> where value is a quoted string, list, bool, or integer.
_KV_RE = re.compile(
    r'''(\w+)\s*=\s*(\[.+?\]|"[^"]*"|'[^']*'|true|false|\d+)''',
    re.DOTALL,
)


def _parse_config(block: str) -> dict:
    config: dict = {}
    for m in _KV_RE.finditer(block):
        key = m.group(1)
        raw = m.group(2).strip()
        if raw.startswith('['):
            # Extract all quoted strings from the list literal.
            config[key] = re.findall(r'''["']([^"']*)["']''', raw)
        elif raw in ('true', 'false'):
            config[key] = raw == 'true'
        elif raw.isdigit():
            config[key] = int(raw)
        else:
            config[key] = raw.strip("\"'")
    return config


def _layer_info(sql_path: Path, models_root: Path) -> tuple[str, str, Optional[str]]:
    """Derive (pipeline, layer, sublayer) from a model file's path."""
    parts = sql_path.relative_to(models_root).parts
    # parts: (pipeline_dir, layer_dir[, sublayer_dir], filename.sql)
    pipeline = 'd' if parts[0] == 'denormalized' else 'n'
    layer = parts[1] if len(parts) > 1 else 'unknown'
    sublayer = parts[2] if len(parts) == 4 else None
    return pipeline, layer, sublayer


def parse_project(dbt_project_path: str | Path) -> dict[tuple[str, str, str], ModelInfo]:
    """
    Scan all .sql files under <dbt_project_path>/models/ and return a dict
    keyed by (pipeline, layer, postgres_name).

    Example key: ('d', 'gold', 'f_sales')
    """
    models_root = Path(dbt_project_path) / 'models'
    result: dict[tuple[str, str, str], ModelInfo] = {}

    for sql_file in sorted(models_root.rglob('*.sql')):
        text = sql_file.read_text(encoding='utf-8', errors='ignore')
        model_name = sql_file.stem
        pipeline, layer, sublayer = _layer_info(sql_file, models_root)

        raw_config: dict = {}
        m = _CONFIG_RE.search(text)
        if m:
            raw_config = _parse_config(m.group(1))

        alias = raw_config.get('alias')
        postgres_name = str(alias) if alias else model_name

        info = ModelInfo(
            file_path=sql_file,
            model_name=model_name,
            postgres_name=postgres_name,
            pipeline=pipeline,
            layer=layer,
            sublayer=sublayer,
            unique_key=raw_config.get('unique_key'),
            materialized=raw_config.get('materialized'),
            raw_config=raw_config,
        )
        result[(pipeline, layer, postgres_name)] = info

    return result


def find_model(
    models: dict[tuple[str, str, str], ModelInfo],
    pipeline: str,
    layer: str,
    postgres_name: str,
) -> Optional[ModelInfo]:
    """Look up a model by its runtime postgres name, pipeline, and layer."""
    return models.get((pipeline, layer, postgres_name))


def has_dbt_unique_key(
    models: dict[tuple[str, str, str], ModelInfo],
    pipeline: str,
    layer: str,
    postgres_name: str,
) -> Optional[bool]:
    """
    Return True if the model declares unique_key, False if it explicitly does
    not, or None if the model file was not found (check skipped).
    """
    info = find_model(models, pipeline, layer, postgres_name)
    if info is None:
        return None
    return info.unique_key is not None
