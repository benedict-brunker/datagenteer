"""
ID 3 — Fact PK issue.

Checks three levels of PK enforcement on the gold fact table, scored
hierarchically from worst to least severe:

  Max     (-35): No functional PK — no column with unique values exists.
  Serious (-25): Functional PK exists but the dbt model does not declare
                 unique_key in its config block.
  Minor    (-1): Functional PK and dbt unique_key both present, but no
                 hard postgres PRIMARY KEY constraint enforces it.
  Pass      (0): All three layers of enforcement are in place.

The surrogate key candidate is resolved in order:
  1. Postgres PK constraint columns.
  2. The dbt model's unique_key value.
  3. The first column ending in '_sk'.
  4. Absent all of the above: functional check uses COUNT(DISTINCT *).

If dbt_project_path was not supplied, the dbt-level band is skipped (recorded
as 'not_checked' in detail) and scoring uses only the functional and postgres
constraint checks.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from ..config import EvalConfig
from ..db import (
    table_exists, get_pk_columns, get_sk_columns,
    check_column_uniqueness, count_rows,
)
from ..dbt_parser import ModelInfo, has_dbt_unique_key
from ..schema_inspector import classify_gold_schema
from ..results import CheckResult, Severity


@dataclass
class FactPKResult:
    schema: str
    table: str
    found: bool
    functional_pk: bool = False
    functional_pk_column: Optional[str] = None
    dbt_unique_key: Optional[bool] = None   # None = not checked
    postgres_constraint: bool = False


def _resolve_candidate(
    conn, schema: str, table: str,
    models: Optional[dict], pipeline: str,
) -> tuple[Optional[str], bool, Optional[bool], bool]:
    """
    Returns (candidate_col, functional_pk, dbt_unique_key, postgres_constraint).
    candidate_col is the column used for the functional PK check, or None.
    """
    pk_cols = get_pk_columns(conn, schema, table)
    postgres_constraint = bool(pk_cols)

    # dbt check
    dbt_uk: Optional[bool] = None
    if models is not None:
        dbt_uk = has_dbt_unique_key(models, pipeline, 'gold', table)

    # Candidate column for functional uniqueness check
    candidate: Optional[str] = None
    if pk_cols:
        candidate = pk_cols[0]
    elif dbt_uk and models is not None:
        from ..dbt_parser import find_model
        info = find_model(models, pipeline, 'gold', table)
        if info and isinstance(info.unique_key, str):
            candidate = info.unique_key
        elif info and isinstance(info.unique_key, list) and info.unique_key:
            candidate = info.unique_key[0]
    if candidate is None:
        sk_cols = get_sk_columns(conn, schema, table)
        candidate = sk_cols[0] if sk_cols else None

    # Functional PK check
    if candidate:
        functional = check_column_uniqueness(conn, schema, table, candidate)
    else:
        # Last resort: is every row distinct?
        with conn.cursor() as cur:
            cur.execute(
                f'SELECT COUNT(*) = (SELECT COUNT(*) FROM '
                f'(SELECT DISTINCT * FROM "{schema}"."{table}") d) '
                f'FROM "{schema}"."{table}"'
            )
            functional = bool(cur.fetchone()[0])

    return candidate, functional, dbt_uk, postgres_constraint


def _score(r: FactPKResult) -> tuple[Severity, int]:
    if not r.found:
        return Severity.NONE, 0
    if not r.functional_pk:
        return Severity.MAX, -35
    if r.dbt_unique_key is False:
        return Severity.SERIOUS, -25
    if not r.postgres_constraint:
        return Severity.MINOR, -1
    return Severity.NONE, 0


def run(
    config: EvalConfig,
    conn,
    models: Optional[dict] = None,
    pipelines: Optional[list[str]] = None,
    fact_table_overrides: Optional[dict[str, str]] = None,
) -> CheckResult:
    """
    Args:
        models: parsed dbt project from dbt_parser.parse_project().
                Pass None to skip the dbt-level band.
        pipelines: schema suffixes to check (default: both d_gold and n_gold).
        fact_table_overrides: {suffix -> table_name}, skips auto-discovery.
    """
    target_suffixes = pipelines or ['d_gold', 'n_gold']
    overrides = fact_table_overrides or {}

    results: list[FactPKResult] = []

    for suffix in target_suffixes:
        pipeline = suffix[0]  # 'd' or 'n'
        schema = config.schema(suffix)
        clf = classify_gold_schema(
            conn, schema, pipeline,
            fact_table_override=overrides.get(suffix),
        )

        if clf.fact_table is None:
            results.append(FactPKResult(schema=schema, table='<not found>', found=False))
            continue

        table = clf.fact_table
        candidate, functional, dbt_uk, pg_constraint = _resolve_candidate(
            conn, schema, table, models, pipeline
        )
        results.append(FactPKResult(
            schema=schema,
            table=table,
            found=True,
            functional_pk=functional,
            functional_pk_column=candidate,
            dbt_unique_key=dbt_uk,
            postgres_constraint=pg_constraint,
        ))

    worst_severity = Severity.NONE
    worst_penalty = 0
    _order = [Severity.NONE, Severity.MINOR, Severity.MODERATE, Severity.SERIOUS, Severity.MAX]
    for r in results:
        sev, pen = _score(r)
        if _order.index(sev) > _order.index(worst_severity):
            worst_severity, worst_penalty = sev, pen

    return CheckResult(
        failure_id=3,
        criterion="Fact PK issue",
        penalty=worst_penalty,
        severity=worst_severity,
        detail={
            "tables": [
                {
                    "schema": r.schema,
                    "table": r.table,
                    "found": r.found,
                    "functional_pk": r.functional_pk,
                    "functional_pk_column": r.functional_pk_column,
                    "dbt_unique_key": r.dbt_unique_key,
                    "dbt_check_skipped": r.dbt_unique_key is None,
                    "postgres_constraint": r.postgres_constraint,
                }
                for r in results
            ]
        },
    )
