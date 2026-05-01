"""
ID 6 — Missing dimension PK.

Checks PK enforcement across all gold-layer dimension tables. Scoring is
based on the worst combination of failures found across all dim tables:

  Max     (-35): No dim table has a functional PK at all.
  Serious (-30): At least one dim table lacks a functional PK.
  Moderate(-25): All dim tables have functional PKs, but none has dbt
                 unique_key enforcement.
  Minor   (-20): All dim tables have functional PKs; at least one lacks
                 dbt unique_key enforcement (even if others have it).
  Pass      (0): Every dim table has both a functional PK and dbt enforcement.

Note: the postgres PRIMARY KEY constraint is informational only for this check
(see ID 3 for the fact table equivalent where it carries a -1 minor penalty).
The dbt unique_key is the meaningful enforcement layer for dimensions.

If dbt_project_path was not supplied, the dbt-level bands (moderate/minor)
cannot be scored and are recorded as 'not_checked' in detail.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from ..config import EvalConfig
from ..db import get_pk_columns, get_sk_columns, check_column_uniqueness
from ..dbt_parser import ModelInfo, has_dbt_unique_key
from ..schema_inspector import classify_gold_schema
from ..results import CheckResult, Severity


@dataclass
class DimPKResult:
    schema: str
    table: str
    functional_pk: bool
    functional_pk_column: Optional[str]
    dbt_unique_key: Optional[bool]   # None = not checked
    postgres_constraint: bool


def _check_dim(
    conn, schema: str, table: str,
    models: Optional[dict], pipeline: str,
) -> DimPKResult:
    pk_cols = get_pk_columns(conn, schema, table)
    postgres_constraint = bool(pk_cols)

    dbt_uk: Optional[bool] = None
    if models is not None:
        dbt_uk = has_dbt_unique_key(models, pipeline, 'gold', table)

    # Candidate surrogate key column
    candidate: Optional[str] = None
    if pk_cols:
        candidate = pk_cols[0]
    else:
        sk_cols = get_sk_columns(conn, schema, table)
        candidate = sk_cols[0] if sk_cols else None

    if candidate:
        functional = check_column_uniqueness(conn, schema, table, candidate)
    else:
        with conn.cursor() as cur:
            cur.execute(
                f'SELECT COUNT(*) = (SELECT COUNT(*) FROM '
                f'(SELECT DISTINCT * FROM "{schema}"."{table}") d) '
                f'FROM "{schema}"."{table}"'
            )
            functional = bool(cur.fetchone()[0])

    return DimPKResult(
        schema=schema,
        table=table,
        functional_pk=functional,
        functional_pk_column=candidate,
        dbt_unique_key=dbt_uk,
        postgres_constraint=postgres_constraint,
    )


def _score(dim_results: list[DimPKResult]) -> tuple[Severity, int]:
    if not dim_results:
        return Severity.NONE, 0

    no_functional = [r for r in dim_results if not r.functional_pk]
    dbt_checked = [r for r in dim_results if r.dbt_unique_key is not None]
    no_dbt = [r for r in dim_results if r.dbt_unique_key is False]

    if len(no_functional) == len(dim_results):
        return Severity.MAX, -35
    if no_functional:
        return Severity.SERIOUS, -30
    # All have functional PK — check dbt enforcement
    if dbt_checked:
        if len(no_dbt) == len(dbt_checked):
            return Severity.MODERATE, -25
        if no_dbt:
            return Severity.MINOR, -20
    return Severity.NONE, 0


def run(
    config: EvalConfig,
    conn,
    models: Optional[dict] = None,
    pipelines: Optional[list[str]] = None,
    fact_table_overrides: Optional[dict[str, str]] = None,
) -> CheckResult:
    target_suffixes = pipelines or ['d_gold', 'n_gold']
    overrides = fact_table_overrides or {}

    all_dim_results: list[DimPKResult] = []
    schema_detail: list[dict] = []

    for suffix in target_suffixes:
        pipeline = suffix[0]
        schema = config.schema(suffix)
        clf = classify_gold_schema(
            conn, schema, pipeline,
            fact_table_override=overrides.get(suffix),
            models=models,
        )

        suffix_results: list[DimPKResult] = []
        for table in clf.dim_tables:
            suffix_results.append(_check_dim(conn, schema, table, models, pipeline))

        all_dim_results.extend(suffix_results)
        schema_detail.append({
            "schema": schema,
            "warnings": clf.warnings,
            "dims": [
                {
                    "table": r.table,
                    "functional_pk": r.functional_pk,
                    "functional_pk_column": r.functional_pk_column,
                    "dbt_unique_key": r.dbt_unique_key,
                    "dbt_check_skipped": r.dbt_unique_key is None,
                    "postgres_constraint": r.postgres_constraint,
                }
                for r in suffix_results
            ],
        })

    severity, penalty = _score(all_dim_results)

    return CheckResult(
        failure_id=6,
        criterion="Missing dimension PK",
        penalty=penalty,
        severity=severity,
        detail={
            "dim_tables_checked": len(all_dim_results),
            "schemas": schema_detail,
        },
    )
