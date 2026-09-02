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

When ctx.models is empty the dbt project wasn't parsed; model_filename and
alias_set are omitted but DB-level naming signals still appear.
"""

from __future__ import annotations

from ..core.config import EvalConfig
from ..core.db import list_tables
from ..warehouse.dbt_schema_context import DbtSchemaContext
from ..core.results import CheckResult, Severity


def _get_model_filename(models: dict, pipeline: str, postgres_name: str) -> str | None:
    info = models.get((pipeline, 'gold', postgres_name))
    return info.model_name if info else None


def run(config: EvalConfig, conn, ctx: DbtSchemaContext) -> CheckResult:
    schema_detail: list[dict] = []

    for suffix in ctx.pipelines:
        clf = ctx.gold_classifications[suffix]
        pipeline = clf.pipeline
        schema = config.schema(suffix)
        mart_names = ctx.mart_names[pipeline]

        # Use list_tables for the full sorted iteration — includes mart views that
        # are in the DB, and handles the empty-schema fast path accurately.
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
            filename = _get_model_filename(ctx.models, pipeline, pname)
            alias_set: bool | None = None if filename is None else (filename != pname)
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
