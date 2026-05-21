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

from ..core.config import EvalConfig
from ..core.db import (
    table_exists, get_pk_columns, get_sk_columns,
    check_column_uniqueness, count_rows,
)
from ..warehouse.dbt_parser import ModelInfo, has_dbt_unique_key, find_silver_model_for_gold
from ..warehouse.schema_inspector import classify_gold_schema, pipeline_for_suffix
from ..core.results import CheckResult, Severity


@dataclass
class FactPKResult:
    schema: str
    table: str
    found: bool
    functional_pk: bool = False
    functional_pk_column: Optional[str] = None
    dbt_unique_key: Optional[bool] = None    # None = model not found / not checked
    silver_unique_key: Optional[bool] = None # None = no matching silver model found
    silver_model: Optional[str] = None       # postgres_name of matched silver model
    postgres_constraint: bool = False


def _resolve_candidate(
    conn, schema: str, table: str,
    models: Optional[dict], pipeline: str,
) -> tuple[Optional[str], bool, Optional[bool], Optional[bool], Optional[str], bool]:
    """
    Returns (candidate_col, functional_pk, dbt_unique_key, silver_unique_key,
             silver_model_name, postgres_constraint).

    dbt_unique_key:   True/False if the gold model was found; None if not found.
    silver_unique_key: True/False if a matching silver model was found; None if not.
    silver_model_name: postgres_name of the matched silver model, or None.
    candidate_col:    column used for the functional PK check, or None.
    """
    pk_cols = get_pk_columns(conn, schema, table)
    postgres_constraint = bool(pk_cols)

    # Gold dbt check
    dbt_uk: Optional[bool] = None
    if models is not None:
        dbt_uk = has_dbt_unique_key(models, pipeline, 'gold', table)

    # Silver dbt check — consult when gold doesn't declare unique_key
    silver_uk: Optional[bool] = None
    silver_model_name: Optional[str] = None
    if models is not None and dbt_uk is not True:
        silver_info = find_silver_model_for_gold(models, pipeline, table)
        if silver_info is not None:
            silver_uk = silver_info.unique_key is not None
            silver_model_name = silver_info.postgres_name

    # Candidate column for functional uniqueness check
    candidate: Optional[str] = None
    if pk_cols:
        candidate = pk_cols[0]
    elif dbt_uk and models is not None:
        from ..warehouse.dbt_parser import find_model
        info = find_model(models, pipeline, 'gold', table)
        if info and isinstance(info.unique_key, str):
            candidate = info.unique_key
        elif info and isinstance(info.unique_key, list) and info.unique_key:
            candidate = info.unique_key[0]
    if candidate is None and silver_uk and models is not None:
        silver_info = find_silver_model_for_gold(models, pipeline, table)
        if silver_info is not None:
            if isinstance(silver_info.unique_key, str):
                candidate = silver_info.unique_key
            elif isinstance(silver_info.unique_key, list) and silver_info.unique_key:
                candidate = silver_info.unique_key[0]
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

    return candidate, functional, dbt_uk, silver_uk, silver_model_name, postgres_constraint


def _score(r: FactPKResult) -> tuple[Severity, int]:
    if not r.found:
        return Severity.NONE, 0
    if not r.functional_pk:
        return Severity.MAX, -35
    # dbt enforcement: satisfied if gold OR silver model declares unique_key.
    # Silver enforcement propagates downstream and is equally valid.
    if r.dbt_unique_key is True or r.silver_unique_key is True:
        pass  # dbt enforced — fall through to postgres constraint check
    elif r.dbt_unique_key is False:
        # Gold model found and lacks unique_key; silver doesn't rescue it.
        return Severity.SERIOUS, -25
    # else: dbt_unique_key is None (gold model not found) → skip dbt band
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
        pipeline = pipeline_for_suffix(suffix)
        schema = config.schema(suffix)
        clf = classify_gold_schema(
            conn, schema, pipeline,
            fact_table_override=overrides.get(suffix),
        )

        fact_tables_to_check = (
            ([clf.fact_table] if clf.fact_table else []) + clf.secondary_fact_tables
        )
        if not fact_tables_to_check:
            results.append(FactPKResult(schema=schema, table='<not found>', found=False))
            continue

        for table in fact_tables_to_check:
            candidate, functional, dbt_uk, silver_uk, silver_model_name, pg_constraint = (
                _resolve_candidate(conn, schema, table, models, pipeline)
            )
            results.append(FactPKResult(
                schema=schema,
                table=table,
                found=True,
                functional_pk=functional,
                functional_pk_column=candidate,
                dbt_unique_key=dbt_uk,
                silver_unique_key=silver_uk,
                silver_model=silver_model_name,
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
                    "silver_unique_key": r.silver_unique_key,
                    "silver_model": r.silver_model,
                    "dbt_check_skipped": r.dbt_unique_key is None and r.silver_unique_key is None,
                    "postgres_constraint": r.postgres_constraint,
                }
                for r in results
            ]
        },
    )
