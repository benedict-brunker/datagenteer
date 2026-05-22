"""
ID 4 — Dimension grain incorrect.

For a simple (non-SCD2) dimension, correct grain means each row represents
one unique entity: COUNT(*) = COUNT(DISTINCT <surrogate_key>).

SCD2 dimensions are detected by the presence of both 'valid_from' and
'valid_to' columns (case-insensitive).  For SCD2 tables the grain is
checked as: COUNT(*) = COUNT(DISTINCT (<sk_col>, valid_from)).  If the
compound grain is correct the table is not penalised.  If not enough
information is available to determine SCD2 grain, the table is flagged
for human review rather than penalised (recorded as 'scd2_detected' in
detail).

Penalty bands (count of dim tables with incorrect grain):
  Max     (-25): All dim tables have incorrect grain.
  Serious (-20): At least 3 dim tables have incorrect grain.
  Moderate(-15): At least 2 dim tables have incorrect grain.
  Minor   (-10): At least 1 dim table has incorrect grain.
  Pass      (0): All dim tables have correct grain.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from ..core.config import EvalConfig
from ..core.db import get_pk_columns, get_sk_columns, check_column_uniqueness, get_columns
from ..warehouse.schema_inspector import classify_gold_schema, pipeline_for_suffix
from ..core.results import CheckResult, Severity

_SCD2_PAIRS = [('valid_from', 'valid_to'), ('effective_from', 'effective_to')]


def _detect_scd2(columns: list[str]) -> Optional[tuple[str, str]]:
    """Return (valid_from_col, valid_to_col) if SCD2 pattern detected, else None."""
    lower = [c.lower() for c in columns]
    for from_col, to_col in _SCD2_PAIRS:
        if from_col in lower and to_col in lower:
            idx_from = lower.index(from_col)
            idx_to = lower.index(to_col)
            return columns[idx_from], columns[idx_to]
    return None


def _grain_key(conn, schema: str, table: str) -> Optional[str]:
    """Return the best surrogate key column to use for grain checking."""
    pk_cols = get_pk_columns(conn, schema, table)
    if pk_cols:
        return pk_cols[0]
    sk_cols = get_sk_columns(conn, schema, table)
    return sk_cols[0] if sk_cols else None


@dataclass
class GrainResult:
    schema: str
    table: str
    grain_correct: bool
    scd2_detected: bool = False
    scd2_grain_correct: Optional[bool] = None
    grain_column: Optional[str] = None
    note: str = ""


def _check_grain(conn, schema: str, table: str) -> GrainResult:
    cols = get_columns(conn, schema, table)
    scd2 = _detect_scd2(cols)
    sk_col = _grain_key(conn, schema, table)

    if scd2:
        valid_from, _ = scd2
        if sk_col:
            # Check compound grain: (sk, valid_from) is unique
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT COUNT(*) = COUNT(DISTINCT ("{sk_col}", "{valid_from}")) '
                    f'FROM "{schema}"."{table}"'
                )
                compound_ok = bool(cur.fetchone()[0])
            return GrainResult(
                schema=schema, table=table,
                grain_correct=compound_ok,
                scd2_detected=True,
                scd2_grain_correct=compound_ok,
                grain_column=sk_col,
            )
        else:
            return GrainResult(
                schema=schema, table=table,
                grain_correct=True,   # benefit of the doubt — flag for review
                scd2_detected=True,
                scd2_grain_correct=None,
                note="SCD2 detected but no surrogate key found; human review needed.",
            )

    if sk_col:
        correct = check_column_uniqueness(conn, schema, table, sk_col)
        return GrainResult(
            schema=schema, table=table,
            grain_correct=correct,
            grain_column=sk_col,
        )

    # No SK column found — use DISTINCT * as a proxy
    with conn.cursor() as cur:
        cur.execute(
            f'SELECT COUNT(*) = (SELECT COUNT(*) FROM '
            f'(SELECT DISTINCT * FROM "{schema}"."{table}") d) '
            f'FROM "{schema}"."{table}"'
        )
        correct = bool(cur.fetchone()[0])
    return GrainResult(
        schema=schema, table=table,
        grain_correct=correct,
        note="No surrogate key found; grain checked via DISTINCT *.",
    )


def _score(incorrect_count: int, total: int) -> tuple[Severity, int]:
    if total == 0:
        return Severity.NONE, 0
    if incorrect_count == total:
        return Severity.MAX, -25
    if incorrect_count >= 3:
        return Severity.SERIOUS, -20
    if incorrect_count >= 2:
        return Severity.MODERATE, -15
    if incorrect_count >= 1:
        return Severity.MINOR, -10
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

    all_results: list[GrainResult] = []
    schema_detail: list[dict] = []

    for suffix in target_suffixes:
        pipeline = pipeline_for_suffix(suffix)
        schema = config.schema(suffix)
        clf = classify_gold_schema(
            conn, schema, pipeline,
            fact_table_override=overrides.get(suffix),
            models=models,
        )

        suffix_results = [_check_grain(conn, schema, t) for t in clf.dim_tables]
        all_results.extend(suffix_results)
        schema_detail.append({
            "schema": schema,
            "warnings": clf.warnings,
            "dims": [
                {
                    "table": r.table,
                    "grain_correct": r.grain_correct,
                    "grain_column": r.grain_column,
                    "scd2_detected": r.scd2_detected,
                    "scd2_grain_correct": r.scd2_grain_correct,
                    "note": r.note,
                }
                for r in suffix_results
            ],
        })

    incorrect = [r for r in all_results if not r.grain_correct]
    severity, penalty = _score(len(incorrect), len(all_results))

    return CheckResult(
        failure_id=4,
        criterion="Dimension grain incorrect",
        penalty=penalty,
        severity=severity,
        detail={
            "dim_tables_checked": len(all_results),
            "incorrect_grain_count": len(incorrect),
            "schemas": schema_detail,
        },
    )
