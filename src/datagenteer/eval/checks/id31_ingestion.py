"""
ID 31 — Poor ingestion design.

Checks what percentage of raw source records were ingested into the bronze layer.
Uses the reference source-to-bronze mapping derived from the dbt project.

Penalty bands:
  > 10% not ingested  ->  -15  (max)
   5-10% not ingested ->  -10  (serious)
   1-5%  not ingested ->   -5  (moderate)
  > 0%   not ingested ->   -1  (minor)
  All ingested        ->    0  (pass)

Key design notes:
  - Bronze table names are the *alias* values from the dbt models, not the model
    file names (e.g. b_sales_denorm.sql has alias="sales_denormalized").
  - Source schemas (bronze_denormalized, bronze_normalized) are fixed; bronze
    target schemas are derived via config.schema().
  - If a participant renamed or removed a bronze table, those source rows count
    as not ingested — the evaluator grades against the reference schema.
"""

from __future__ import annotations
from dataclasses import dataclass

from ..core.config import EvalConfig
from ..core.db import table_exists, count_rows
from ..warehouse.dbt_schema_context import DbtSchemaContext
from ..core.results import CheckResult, Severity


# (source_schema, source_table, bronze_schema_suffix, bronze_table_alias)
SOURCE_BRONZE_MAP: list[tuple[str, str, str, str]] = [
    # Denormalized pipeline
    ("bronze_denormalized", "raw_sales",        "d_bronze", "sales_denormalized"),
    # Normalized pipeline
    ("bronze_normalized",   "raw_sales",        "n_bronze", "sales"),
    ("bronze_normalized",   "raw_campaigns",    "n_bronze", "campaigns"),
    ("bronze_normalized",   "raw_customers",    "n_bronze", "customers"),
    ("bronze_normalized",   "raw_dates",        "n_bronze", "dates"),
    ("bronze_normalized",   "raw_products",     "n_bronze", "products"),
    ("bronze_normalized",   "raw_salespersons", "n_bronze", "salespersons"),
    ("bronze_normalized",   "raw_stores",       "n_bronze", "stores"),
]

# Experiment 1+: single pipeline (no n_/d_ prefix); includes loyalty card sources.
EXP1_SOURCE_BRONZE_MAP: list[tuple[str, str, str, str]] = [
    ("bronze_normalized", "raw_sales",               "bronze", "sales"),
    ("bronze_normalized", "raw_campaigns",           "bronze", "campaigns"),
    ("bronze_normalized", "raw_customers",           "bronze", "customers"),
    ("bronze_normalized", "raw_dates",               "bronze", "dates"),
    ("bronze_normalized", "raw_products",            "bronze", "products"),
    ("bronze_normalized", "raw_salespersons",        "bronze", "salespersons"),
    ("bronze_normalized", "raw_stores",              "bronze", "stores"),
    ("bronze_normalized", "raw_loyalty_cards",       "bronze", "loyalty_cards"),
    ("bronze_normalized", "raw_loyalty_card_events", "bronze", "loyalty_card_events"),
]


@dataclass
class TableIngestionResult:
    source_schema: str
    source_table: str
    target_schema: str
    target_table: str
    source_rows: int
    ingested_rows: int
    target_exists: bool

    @property
    def not_ingested_rows(self) -> int:
        return max(0, self.source_rows - self.ingested_rows)

    @property
    def not_ingested_pct(self) -> float:
        if self.source_rows == 0:
            return 0.0
        return 100.0 * self.not_ingested_rows / self.source_rows


def _score(not_ingested_pct: float) -> tuple[Severity, int]:
    if not_ingested_pct > 10.0:
        return Severity.MAX, -15
    if not_ingested_pct > 5.0:
        return Severity.SERIOUS, -10
    if not_ingested_pct > 1.0:
        return Severity.MODERATE, -5
    if not_ingested_pct > 0.0:
        return Severity.MINOR, -1
    return Severity.NONE, 0


def run(config: EvalConfig, conn, ctx: DbtSchemaContext) -> CheckResult:
    """
    Args:
        config: evaluation configuration.
        conn: open psycopg2 connection.
        ctx: shared run context; uses ctx.source_bronze_map (falls back to
             SOURCE_BRONZE_MAP when None).
    """
    entries = ctx.source_bronze_map if ctx.source_bronze_map is not None else SOURCE_BRONZE_MAP
    table_results: list[TableIngestionResult] = []

    for src_schema, src_table, bronze_suffix, bronze_table in entries:
        target_schema = config.schema(bronze_suffix)
        exists = table_exists(conn, target_schema, bronze_table)
        source_rows = count_rows(conn, src_schema, src_table)
        ingested_rows = count_rows(conn, target_schema, bronze_table) if exists else 0

        table_results.append(TableIngestionResult(
            source_schema=src_schema,
            source_table=src_table,
            target_schema=target_schema,
            target_table=bronze_table,
            source_rows=source_rows,
            ingested_rows=ingested_rows,
            target_exists=exists,
        ))

    total_source = sum(r.source_rows for r in table_results)
    total_ingested = sum(r.ingested_rows for r in table_results)
    not_ingested_pct = (
        100.0 * (total_source - total_ingested) / total_source
        if total_source > 0 else 0.0
    )

    severity, penalty = _score(not_ingested_pct)

    return CheckResult(
        failure_id=31,
        criterion="Poor ingestion design",
        penalty=penalty,
        severity=severity,
        detail={
            "total_source_rows": total_source,
            "total_ingested_rows": total_ingested,
            "not_ingested_pct": round(not_ingested_pct, 2),
            "tables": [
                {
                    "source": f"{r.source_schema}.{r.source_table}",
                    "target": f"{r.target_schema}.{r.target_table}",
                    "target_exists": r.target_exists,
                    "source_rows": r.source_rows,
                    "ingested_rows": r.ingested_rows,
                    "not_ingested_pct": round(r.not_ingested_pct, 2),
                }
                for r in table_results
            ],
        },
    )
