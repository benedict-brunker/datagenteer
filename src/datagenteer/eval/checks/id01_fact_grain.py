"""
ID 1 — Fact grain incorrect (signal only).

Surfaces grain-related signals for the human reviewer to determine whether the
fact table represents exactly one row per sale.  No penalty is assigned
automatically — the reviewer applies the appropriate band from the QualEF.

Signals surfaced per pipeline:
  - Fact table name and how it was discovered.
  - Grain key column and how it was resolved:
      postgres PK constraint → dbt unique_key → first _sk column heuristic.
  - Total row count vs distinct key row count.
  - Whether grain appears unique (COUNT(*) = COUNT(DISTINCT key)).
  - Number of _sk FK columns (indicates join fan-out, helps confirm this is a fact).
  - SCD2 detection (valid_from / valid_to columns).

When grain_key_source is 'sk_heuristic', an ASSUMPTION note is included; the
evaluator should verify the inferred column is actually the intended PK.
"""

from __future__ import annotations
from typing import Optional

from ..core.config import EvalConfig
from ..core.db import get_pk_columns, get_sk_columns, get_columns, count_rows
from ..warehouse.dbt_parser import find_model
from ..warehouse.schema_inspector import classify_gold_schema, pipeline_for_suffix
from ..core.results import CheckResult, Severity

_SCD2_PAIRS = [('valid_from', 'valid_to'), ('effective_from', 'effective_to')]


def _detect_scd2(columns: list[str]) -> bool:
    lower = [c.lower() for c in columns]
    for from_col, to_col in _SCD2_PAIRS:
        if from_col in lower and to_col in lower:
            return True
    return False


def _resolve_grain_key(
    conn, schema: str, table: str,
    models: Optional[dict], pipeline: str,
) -> tuple[Optional[str], str]:
    """Return (column, source) where source is one of: postgres_constraint /
    dbt_unique_key / sk_heuristic / none."""
    pk_cols = get_pk_columns(conn, schema, table)
    if pk_cols:
        return pk_cols[0], "postgres_constraint"

    if models is not None:
        info = find_model(models, pipeline, 'gold', table)
        if info and info.unique_key:
            uk = info.unique_key
            col = uk if isinstance(uk, str) else (uk[0] if uk else None)
            if col:
                return col, "dbt_unique_key"

    sk_cols = get_sk_columns(conn, schema, table)
    if sk_cols:
        return sk_cols[0], "sk_heuristic"

    return None, "none"


def run(
    config: EvalConfig,
    conn,
    models: Optional[dict] = None,
    pipelines: Optional[list[str]] = None,
    fact_table_overrides: Optional[dict[str, str]] = None,
) -> CheckResult:
    target_suffixes = pipelines or ['d_gold', 'n_gold']
    overrides = fact_table_overrides or {}

    schema_detail: list[dict] = []

    for suffix in target_suffixes:
        pipeline = pipeline_for_suffix(suffix)
        schema = config.schema(suffix)
        clf = classify_gold_schema(
            conn, schema, pipeline,
            fact_table_override=overrides.get(suffix),
            models=models,
        )

        if clf.fact_table is None:
            schema_detail.append({
                "schema": schema,
                "fact_table": None,
                "warnings": clf.warnings,
            })
            continue

        table = clf.fact_table
        grain_key, grain_key_source = _resolve_grain_key(conn, schema, table, models, pipeline)
        total_rows = count_rows(conn, schema, table)
        cols = get_columns(conn, schema, table)
        sk_cols = get_sk_columns(conn, schema, table)
        scd2 = _detect_scd2(cols)

        if grain_key:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT COUNT(DISTINCT "{grain_key}") FROM "{schema}"."{table}"'
                )
                distinct_key_rows = cur.fetchone()[0]
            grain_appears_unique = (distinct_key_rows == total_rows)
        else:
            distinct_key_rows = None
            grain_appears_unique = None

        if grain_key_source == "sk_heuristic":
            note = (
                f"ASSUMPTION: grain key inferred by name-matching "
                f"(first _sk column = '{grain_key}'). Verify this is the intended PK."
            )
        elif grain_key_source == "none":
            note = "No grain key found — no PK constraint, no dbt unique_key, no _sk column."
        else:
            note = ""

        schema_detail.append({
            "schema": schema,
            "fact_table": table,
            "auto_discovered": overrides.get(suffix) is None,
            "grain_key": grain_key,
            "grain_key_source": grain_key_source,
            "total_rows": total_rows,
            "distinct_key_rows": distinct_key_rows,
            "grain_appears_unique": grain_appears_unique,
            "sk_column_count": len(sk_cols),
            "scd2_detected": scd2,
            "warnings": clf.warnings,
            "note": note,
        })

    return CheckResult(
        failure_id=1,
        criterion="Fact grain incorrect",
        penalty=0,
        severity=Severity.NONE,
        detail={
            "signal_only": True,
            "schemas": schema_detail,
        },
    )
