"""
ID 2 — Duplicate fact rows.

Checks the gold-layer fact table for duplicate rows.  Agents and humans choose
their own fact table names and aliases, so this check does not hardcode a
table name.  Resolution order per pipeline suffix (e.g. 'd_gold', 'n_gold'):

  1. Explicit override via `fact_table_overrides` — use that table name.
  2. Auto-discovery — find the table/view in the schema with the most surrogate
     key columns (_sk suffix).  The fact table joins to every dimension, so it
     accumulates the highest _sk count; dimension tables may also carry one or
     two _sk FKs but fewer overall.  The top-ranked candidate is used.  If
     multiple tables tie for first, the tie is noted in `detail` and the first
     alphabetically is used.  If no table has >= 2 _sk columns, the result is
     recorded as "not found" with penalty 0 (absence is scored elsewhere).

One fact table per pipeline is expected.  If evaluation of multiple fact tables
becomes necessary, revisit this logic.

'Duplicate rows' = total_rows - COUNT(DISTINCT *) — works on both tables and
views.

A secondary check runs when a PRIMARY KEY constraint exists: duplicate PK
values are counted and reported informational-only (they feed ID 3, not ID 2).

Penalty bands (applied to the worst duplicate_pct):
  > 10% duplicate  ->  -35  (max)
   5-10% duplicate ->  -30  (serious)
   1-5%  duplicate ->  -25  (moderate)
  > 0%   duplicate ->  -20  (minor)
  No duplicates    ->    0  (pass)

Canonical reference on main branch of retail_dbt_agentic/robotic:
  'n_gold' -> 'sales'  (g_fct_sales.sql, alias="sales")
  'd_gold' -> none     (agents/humans build this during experiments)
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

from ..core.config import EvalConfig
from ..core.db import table_exists, find_fact_table_candidates, get_pk_columns
from ..warehouse.schema_inspector import classify_gold_schema, pipeline_for_suffix
from ..core.results import CheckResult, Severity


@dataclass
class FactCheckResult:
    schema: str
    table: str
    found: bool
    auto_discovered: bool = False
    sk_count: Optional[int] = None
    candidate_tie: bool = False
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


def _check_table(
    conn, schema: str, table: str, auto_discovered: bool,
    sk_count: Optional[int] = None, candidate_tie: bool = False,
) -> FactCheckResult:
    result = FactCheckResult(
        schema=schema,
        table=table,
        found=False,
        auto_discovered=auto_discovered,
        sk_count=sk_count,
        candidate_tie=candidate_tie,
    )
    if not table_exists(conn, schema, table):
        return result

    result.found = True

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

    # Secondary PK check — informational only, feeds ID 3 scoring.
    pk_cols = get_pk_columns(conn, schema, table)
    result.pk_columns = pk_cols
    if pk_cols:
        pk_expr = ", ".join(f'"{c}"' for c in pk_cols)
        with conn.cursor() as cur:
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
        pipelines: schema suffixes to check, e.g. ["d_gold", "n_gold"].
                   Defaults to both.
        fact_table_overrides: maps schema_suffix -> fact table name.  When
            provided for a suffix, that table is used directly.  When absent,
            the fact table is auto-discovered via the surrogate-key heuristic.
    """
    target_suffixes = pipelines or ["d_gold", "n_gold"]
    overrides = fact_table_overrides or {}

    all_results: list[FactCheckResult] = []

    for suffix in target_suffixes:
        schema = config.schema(suffix)
        pipeline = pipeline_for_suffix(suffix)
        clf = classify_gold_schema(conn, schema, pipeline,
                                   fact_table_override=overrides.get(suffix))

        if clf.fact_table:
            sk_count = None
            if suffix not in overrides:
                candidates = find_fact_table_candidates(conn, schema)
                if candidates:
                    top_name, top_sk_count = candidates[0]
                    tie = len(candidates) > 1 and candidates[1][1] == top_sk_count
                    sk_count = top_sk_count
                    all_results.append(
                        _check_table(conn, schema, top_name,
                                     auto_discovered=True, sk_count=top_sk_count, candidate_tie=tie)
                    )
                else:
                    all_results.append(
                        FactCheckResult(schema=schema, table="<not found>", found=False, auto_discovered=True)
                    )
            else:
                all_results.append(
                    _check_table(conn, schema, clf.fact_table, auto_discovered=False)
                )
        else:
            all_results.append(
                FactCheckResult(schema=schema, table="<not found>", found=False, auto_discovered=True)
            )

        # Check secondary fact tables (e.g. loyalty_card_events in Exp 1).
        for sec_table in clf.secondary_fact_tables:
            all_results.append(
                _check_table(conn, schema, sec_table, auto_discovered=True)
            )

    found = [r for r in all_results if r.found]
    worst_pct = max((r.duplicate_pct for r in found), default=0.0)
    severity, penalty = _score(worst_pct)

    return CheckResult(
        failure_id=2,
        criterion="Duplicate fact rows",
        penalty=penalty,
        severity=severity,
        detail={
            "worst_duplicate_pct": round(worst_pct, 2),
            "fact_tables_found": len(found),
            "tables": [
                {
                    "schema": r.schema,
                    "table": r.table,
                    "found": r.found,
                    "auto_discovered": r.auto_discovered,
                    "sk_count": r.sk_count,
                    "candidate_tie": r.candidate_tie,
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
                for r in all_results
            ],
        },
    )
