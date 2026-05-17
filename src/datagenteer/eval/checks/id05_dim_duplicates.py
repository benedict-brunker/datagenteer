"""
ID 5 — Duplicate dimension rows.  (P->H)

Checks for duplicate rows across all gold-layer dimension tables.
'Duplicate rows' = COUNT(*) - COUNT(DISTINCT *).

SCD2 tables (detected by valid_from/valid_to columns) are excluded from the
DISTINCT * check because their repeated entity rows are intentional.  They are
flagged in detail as 'scd2_detected' and left for human review rather than
being penalised automatically.

Penalty bands apply to the aggregate duplicate percentage across all
non-SCD2 dim tables (total_duplicates / total_rows):
  Max     (-35): > 10%
  Serious (-30): 5-10%
  Moderate(-25): 1-5%
  Minor   (-15): > 0%
  Pass      (0): No duplicates.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from ..core.config import EvalConfig
from ..core.db import get_columns
from ..warehouse.schema_inspector import classify_gold_schema, pipeline_for_suffix
from ..checks.id04_dim_grain import _detect_scd2
from ..core.results import CheckResult, Severity


@dataclass
class DimDuplicateResult:
    schema: str
    table: str
    scd2_detected: bool
    total_rows: int = 0
    duplicate_rows: int = 0

    @property
    def duplicate_pct(self) -> float:
        if self.total_rows == 0:
            return 0.0
        return 100.0 * self.duplicate_rows / self.total_rows


def _check_table(conn, schema: str, table: str) -> DimDuplicateResult:
    cols = get_columns(conn, schema, table)
    scd2 = _detect_scd2(cols)

    result = DimDuplicateResult(schema=schema, table=table, scd2_detected=bool(scd2))

    if scd2:
        # Don't check DISTINCT * on SCD2 tables — duplicates are intentional.
        return result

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
        total, unique = cur.fetchone()

    result.total_rows = total
    result.duplicate_rows = max(0, total - unique)
    return result


def _score(duplicate_pct: float) -> tuple[Severity, int]:
    if duplicate_pct > 10.0:
        return Severity.MAX, -35
    if duplicate_pct > 5.0:
        return Severity.SERIOUS, -30
    if duplicate_pct > 1.0:
        return Severity.MODERATE, -25
    if duplicate_pct > 0.0:
        return Severity.MINOR, -15
    return Severity.NONE, 0


def run(
    config: EvalConfig,
    conn,
    models=None,
    pipelines: Optional[list[str]] = None,
    fact_table_overrides: Optional[dict[str, str]] = None,
) -> CheckResult:
    target_suffixes = pipelines or ['d_gold', 'n_gold']
    overrides = fact_table_overrides or {}

    all_results: list[DimDuplicateResult] = []
    schema_detail: list[dict] = []

    for suffix in target_suffixes:
        pipeline = pipeline_for_suffix(suffix)
        schema = config.schema(suffix)
        clf = classify_gold_schema(
            conn, schema, pipeline,
            fact_table_override=overrides.get(suffix),
            models=models,
        )

        suffix_results = [_check_table(conn, schema, t) for t in clf.dim_tables]
        all_results.extend(suffix_results)
        schema_detail.append({
            "schema": schema,
            "warnings": clf.warnings,
            "dims": [
                {
                    "table": r.table,
                    "scd2_detected": r.scd2_detected,
                    "total_rows": r.total_rows,
                    "duplicate_rows": r.duplicate_rows,
                    "duplicate_pct": round(r.duplicate_pct, 2),
                }
                for r in suffix_results
            ],
        })

    scoreable = [r for r in all_results if not r.scd2_detected]
    total_rows = sum(r.total_rows for r in scoreable)
    total_dupes = sum(r.duplicate_rows for r in scoreable)
    agg_pct = 100.0 * total_dupes / total_rows if total_rows > 0 else 0.0

    severity, penalty = _score(agg_pct)

    return CheckResult(
        failure_id=5,
        criterion="Duplicate dimension rows",
        penalty=penalty,
        severity=severity,
        detail={
            "aggregate_duplicate_pct": round(agg_pct, 2),
            "scd2_tables_excluded": sum(1 for r in all_results if r.scd2_detected),
            "schemas": schema_detail,
        },
    )
