"""
ID 32 — Poorly organized warehouse.

Checks that gold-layer mart models are materialized as views, not persistent
tables.  Star schema models (gold/star/) should be persistent tables; mart
models (gold/mart/) should be views because they represent analytical queries
that change frequently.

Scoring:
  Moderate (-5): Any mart relation is a persistent BASE TABLE.
  Pass       (0): All mart relations are views (or no mart models exist).

Note: max and serious bands are deliberately null for this criterion — the
most serious materialization failures (e.g. entire star schema as views) are
captured by IDs 3 and 6 (PK enforcement gaps).

Requires ctx.models to identify which postgres relations correspond to mart
models.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from ..core.config import EvalConfig
from ..core.db import get_relation_types
from ..warehouse.dbt_parser import ModelInfo
from ..warehouse.dbt_schema_context import DbtSchemaContext
from ..core.results import CheckResult, Severity


@dataclass
class MartRelationResult:
    schema: str
    postgres_name: str
    found_in_db: bool
    table_type: Optional[str]   # 'BASE TABLE', 'VIEW', or None if not found


def run(config: EvalConfig, conn, ctx: DbtSchemaContext) -> CheckResult:
    all_results: list[MartRelationResult] = []
    schema_detail: list[dict] = []

    for suffix in ctx.pipelines:
        pipeline_char = ctx.gold_classifications[suffix].pipeline
        gold_schema = config.schema(suffix)

        mart_models: list[ModelInfo] = [
            info for (pip, layer, _), info in ctx.models.items()
            if pip == pipeline_char and layer == 'gold' and info.sublayer == 'mart'
        ]

        if not mart_models:
            schema_detail.append({
                "schema": gold_schema,
                "mart_models_found_in_dbt": 0,
                "relations": [],
            })
            continue

        names = [m.postgres_name for m in mart_models]
        types = get_relation_types(conn, gold_schema, names)

        suffix_results: list[MartRelationResult] = []
        for model in mart_models:
            t = types.get(model.postgres_name)
            suffix_results.append(MartRelationResult(
                schema=gold_schema,
                postgres_name=model.postgres_name,
                found_in_db=t is not None,
                table_type=t,
            ))

        all_results.extend(suffix_results)
        schema_detail.append({
            "schema": gold_schema,
            "mart_models_found_in_dbt": len(mart_models),
            "relations": [
                {
                    "postgres_name": r.postgres_name,
                    "found_in_db": r.found_in_db,
                    "table_type": r.table_type,
                    "is_table": r.table_type == "BASE TABLE",
                }
                for r in suffix_results
            ],
        })

    persistent = [r for r in all_results if r.table_type == "BASE TABLE"]

    if persistent:
        severity, penalty = Severity.MODERATE, -5
    else:
        severity, penalty = Severity.NONE, 0

    return CheckResult(
        failure_id=32,
        criterion="Poorly organized warehouse",
        penalty=penalty,
        severity=severity,
        detail={
            "mart_relations_checked": len(all_results),
            "mart_relations_as_table": len(persistent),
            "schemas": schema_detail,
        },
    )
