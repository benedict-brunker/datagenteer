"""
ID 2 — Duplicate fact rows.

Checks the gold fact table(s) for duplicate rows.

'Duplicate rows' = rows beyond the first occurrence of each unique combination
of all column values.  Formally: total_rows - COUNT(DISTINCT *).

A secondary check is run when a PRIMARY KEY constraint exists on the table:
duplicate PK values are counted and reported, but do not affect the penalty
score — their presence informs the ID 3 (Fact PK issue) criterion instead.

Penalty bands (applied to the worst duplicate_pct across both pipeline tracks):
  > 10% duplicate  →  -35  (max)
   5-10% duplicate →  -30  (serious)
   1-5%  duplicate →  -25  (moderate)
  > 0%   duplicate →  -20  (minor)
  No duplicates    →    0  (pass)

Reference fact table locations (schema_suffix → postgres table name):
  'd_gold' → 'fact_sales'     (materialized as VIEW; no alias in model)
  'n_gold' → 'sales'          (g_fct_sales.sql, alias="sales")

If the agent under evaluation has renamed the fact table, pass the override
via `fact_table_overrides`, e.g. {"d_gold": "my_renamed_fact"}.

Scoring uses the worst-case duplicate percentage across all pipeline tracks
that have an existing fact table.  If you are evaluating a single pipeline,
pass `pipelines=["d_gold"]` or `pipelines=["n_gold"]` to restrict the check.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

from ..config import EvalConfig
from ..db import table_exists, get_pk_columns
from ..results import CheckResult, Severity


REFERENCE_FACT_TABLES: dict[str, str] = {
    "d_gold": "fact_sales",
    "n_gold": "sales",
}


@dataclass
class FactDuplicateResult:
    schema: str
    table: str
    exists: bool
    total_rows: int = 0
    duplicate_rows: int = 0
    pk_columns: list[str] = field(default_factory=list)
    pk_duplicate_rows: Optional[int] = None

    @property
    def duplicate_pct(self) -> float:
        if self.total_rows == 0:
            return 0.0
        return 100.0 * self.duplicate_rows / self.total_rows

    @property
    def pk_duplicate_pct(self) -> Optional[float]:
        if self.pk_duplicate_rows is None or self.total_rows == 0:
            return None
        return 100.0 * self.pk_duplicate_rows / self.total_rows


def _check_fact_table(conn, schema: str, table: str) -> FactDuplicateResult:
    result = FactDuplicateResult(schema=schema, table=table, exists=False)

    if not table_exists(conn, schema, table):
        return result

    result.exists = True

    # Count total rows and distinct rows.
    # Works on both tables and views; DISTINCT * handles all column types.
    with conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT
                COUNT(*) AS total_rows,
                (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM "{schema}"."{table}") d)
                    AS unique_rows
            FROM "{schema}"."{table}"
            """
        )
        total_rows, unique_rows = cur.fetchone()

    result.total_rows = total_rows
    result.duplicate_rows = max(0, total_rows - unique_rows)

    # Secondary PK check (informational — feeds ID 3 scoring, not ID 2 penalty).
    pk_cols = get_pk_columns(conn, schema, table)
    result.pk_columns = pk_cols
    if pk_cols:
        pk_expr = ", ".join(f'"{c}"' for c in pk_cols)
        with conn.cursor() as cur:
            # COUNT(DISTINCT (col1, col2)) counts distinct row constructors in PostgreSQL.
            cur.execute(
                f'SELECT COUNT(*) - COUNT(DISTINCT ({pk_expr})) FROM "{schema}"."{table}"'
            )
            result.pk_duplicate_rows = cur.fetchone()[0]

    return result


def _score(duplicate_pct: float) -> tuple[Severity, int]:
    if duplicate_pct > 10.0:
        return Severity.MAX, -35
    if duplicate_pct > 5.0:
        return Severity.SERIOUS, -30
    if duplicate_pct > 1.0:
        return Severity.MODERATE, -25
    if duplicate_pct > 0.0:
        return Severity.MINOR, -20
    return Severity.NONE, 0


def run(
    config: EvalConfig,
    conn,
    pipelines: Optional[list[str]] = None,
    fact_table_overrides: Optional[dict[str, str]] = None,
) -> CheckResult:
    """
    Args:
        config: evaluation configuration.
        conn: open psycopg2 connection.
        pipelines: which schema suffixes to check; defaults to all in
            REFERENCE_FACT_TABLES.  Pass ["d_gold"] for denormalized-only, etc.
        fact_table_overrides: maps schema_suffix to table name, overriding
            reference defaults.  Useful when the agent renamed the fact table.
    """
    target_suffixes = pipelines or list(REFERENCE_FACT_TABLES.keys())
    overrides = fact_table_overrides or {}

    table_results: list[FactDuplicateResult] = []
    for suffix in target_suffixes:
        schema = config.schema(suffix)
        table = overrides.get(suffix, REFERENCE_FACT_TABLES[suffix])
        table_results.append(_check_fact_table(conn, schema, table))

    existing = [r for r in table_results if r.exists]
    worst_pct = max((r.duplicate_pct for r in existing), default=0.0)
    severity, penalty = _score(worst_pct)

    return CheckResult(
        failure_id=2,
        criterion="Duplicate fact rows",
        penalty=penalty,
        severity=severity,
        detail={
            "worst_duplicate_pct": round(worst_pct, 2),
            "tables": [
                {
                    "schema": r.schema,
                    "table": r.table,
                    "exists": r.exists,
                    "total_rows": r.total_rows,
                    "duplicate_rows": r.duplicate_rows,
                    "duplicate_pct": round(r.duplicate_pct, 2),
                    "pk_columns": r.pk_columns,
                    "pk_duplicate_rows": r.pk_duplicate_rows,
                    "pk_duplicate_pct": (
                        round(r.pk_duplicate_pct, 2)
                        if r.pk_duplicate_pct is not None else None
                    ),
                }
                for r in table_results
            ],
        },
    )
