"""
ID 30 — Naming issues (signal only).

Surfaces gold-schema naming patterns for the human reviewer to identify
inconsistencies between model filenames, postgres relation names, and expected
naming conventions.  No penalty is assigned automatically.

Signals surfaced per pipeline:
  - All gold relations with model filename (if known from dbt project) and postgres
    name, flagged where an alias makes them differ.
  - Classification of each relation: fact / dim / mart / unclassified.
  - Count of unclassified relations (strongest signal of naming confusion).
  - Whether dimension relations consistently use the 'dim_' prefix.

When models is None (dbt project not parsed), model_filename and alias_set are
omitted but DB-level naming signals (classifications, unclassified count) still appear.
"""

from __future__ import annotations
from typing import Optional

from ..core.config import EvalConfig
from ..core.db import list_tables
from ..warehouse.schema_inspector import classify_gold_schema, pipeline_for_suffix
from ..core.results import CheckResult, Severity


def _get_model_filename(models: Optional[dict], pipeline: str, postgres_name: str) -> Optional[str]:
    if models is None:
        return None
    info = models.get((pipeline, 'gold', postgres_name))
    return info.model_name if info else None


def _mart_postgres_names(models: Optional[dict], pipeline: str) -> frozenset[str]:
    if models is None:
        return frozenset()
    return frozenset(
        pn for (pip, lyr, pn), info in models.items()
        if pip == pipeline and lyr == 'gold' and getattr(info, 'sublayer', None) == 'mart'
    )


def run(
    config: EvalConfig,
    conn,
    models: Optional[dict] = None,
    pipelines: Optional[list[str]] = None,
) -> CheckResult:
    target_suffixes = pipelines or ['d_gold', 'n_gold']

    schema_detail: list[dict] = []

    for suffix in target_suffixes:
        pipeline = pipeline_for_suffix(suffix)
        schema = config.schema(suffix)
        all_tables = list_tables(conn, schema)

        if not all_tables:
            schema_detail.append({
                "schema": schema,
                "relations": [],
                "unclassified_count": 0,
                "dim_prefix_consistent": None,
                "warnings": [],
            })
            continue

        clf = classify_gold_schema(conn, schema, pipeline, models=models)
        mart_names = _mart_postgres_names(models, pipeline)

        classif: dict[str, str] = {}
        if clf.fact_table:
            classif[clf.fact_table] = "fact"
        for t in clf.dim_tables:
            classif[t] = "dim"
        for t in mart_names:
            classif[t] = "mart"
        for t in clf.unclassified:
            classif[t] = "unclassified"

        relations = []
        for pname in sorted(all_tables):
            filename = _get_model_filename(models, pipeline, pname)
            alias_set: Optional[bool] = None if filename is None else (filename != pname)
            relations.append({
                "postgres_name": pname,
                "model_filename": filename,
                "alias_set": alias_set,
                "classification": classif.get(pname, "unclassified"),
            })

        dim_names = [r["postgres_name"] for r in relations if r["classification"] == "dim"]
        if dim_names:
            all_with_prefix = all(n.startswith("dim_") for n in dim_names)
            none_with_prefix = all(not n.startswith("dim_") for n in dim_names)
            dim_prefix_consistent = all_with_prefix or none_with_prefix
        else:
            dim_prefix_consistent = None

        schema_detail.append({
            "schema": schema,
            "relations": relations,
            "unclassified_count": sum(1 for r in relations if r["classification"] == "unclassified"),
            "dim_prefix_consistent": dim_prefix_consistent,
            "warnings": clf.warnings,
        })

    return CheckResult(
        failure_id=30,
        criterion="Naming issues",
        penalty=0,
        severity=Severity.NONE,
        detail={
            "signal_only": True,
            "schemas": schema_detail,
        },
    )
