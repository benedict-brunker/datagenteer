"""
ID 9 — Missing additional keys.

Checks that business-level *_id keys are preserved alongside surrogate keys
throughout the warehouse.  Losing these keys constitutes data loss: analysts
familiar with natural keys lose the ability to trace rows back to source
systems.

The expected _id columns per entity are derived from the bronze dev schemas
(not the prod/raw schemas — those are checked separately as data-loss evidence).
Dates is the one entity that has no _id key.

Penalty bands:
  Max     (-25): _id column(s) absent from the bronze dev schema (data loss
                 from the very first layer — the most serious violation).
  Serious (-20): Present in bronze but absent from ALL non-bronze star schema
                 tables.
  Moderate(-10): Present in bronze; more than one gold star table is missing
                 its _id column.
  Minor    (-5): Present in bronze; exactly one gold star table is missing its
                 _id column.
  Pass      (0): All expected _id columns present in bronze and all gold star
                 tables.

Scoring uses the worst band across all entities checked.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from ..config import EvalConfig
from ..db import column_exists, list_tables, get_columns
from ..schema_inspector import classify_gold_schema, KNOWN_DIM_ENTITIES
from ..results import CheckResult, Severity

# Entities with known _id columns.  Update when new entities are added.
# Key = entity keyword (matches KNOWN_DIM_ENTITIES), value = _id column name.
ENTITY_ID_COLUMNS: dict[str, str] = {
    "customers":   "customer_id",
    "products":    "product_id",
    "stores":      "store_id",
    "salespersons": "salesperson_id",
    "campaigns":   "campaign_id",
    "sales":       "sales_id",   # fact table entity
}
# 'dates' intentionally excluded — no _id key in this schema.

# Bronze dev schema table aliases on the starting (main) branch.
# These are the canonical table names in the bronze dev schemas.
BRONZE_TABLE_ALIASES: dict[str, list[str]] = {
    "d_bronze": ["sales_denormalized"],           # carries sales_id + all dim _ids
    "n_bronze": ["sales", "campaigns", "customers",
                 "products", "salespersons", "stores"],
}


def _entity_for_table(table_name: str) -> Optional[str]:
    """Return the entity keyword for a table name, or None if unrecognised."""
    lower = table_name.lower()
    # Check fact-like names
    if "sales" in lower and "denorm" not in lower:
        return "sales"
    for entity in ENTITY_ID_COLUMNS:
        if entity in lower:
            return entity
    return None


@dataclass
class EntityKeyCheck:
    entity: str
    id_column: str
    bronze_schema: str
    bronze_table: str
    bronze_has_id: bool
    gold_missing: list[str]   # gold table names missing the _id column
    gold_checked: list[str]   # all gold tables where this entity was looked for


def _score(checks: list[EntityKeyCheck]) -> tuple[Severity, int]:
    # Max: any entity is missing its _id from bronze
    if any(not c.bronze_has_id for c in checks):
        return Severity.MAX, -25

    # Count gold misses across all entities
    total_gold_missing = sum(len(c.gold_missing) for c in checks)

    if total_gold_missing == 0:
        return Severity.NONE, 0

    # Serious: all non-bronze star schema tables are missing ALL _ids
    total_gold_checked = sum(len(c.gold_checked) for c in checks)
    if total_gold_missing == total_gold_checked:
        return Severity.SERIOUS, -20

    if total_gold_missing > 1:
        return Severity.MODERATE, -10

    return Severity.MINOR, -5


def run(
    config: EvalConfig,
    conn,
    pipelines: Optional[list[str]] = None,
) -> CheckResult:
    """
    Args:
        pipelines: gold schema suffixes to check (default: both d_gold and n_gold).
                   Bronze schemas are always checked regardless of this argument.
    """
    target_gold_suffixes = pipelines or ['d_gold', 'n_gold']

    # --- Bronze dev schema checks ---
    # Discover _id columns that exist in bronze (not hardcoded — we read from DB).
    # This handles the case where an agent modified even the bronze layer.
    bronze_id_presence: dict[str, bool] = {entity: False for entity in ENTITY_ID_COLUMNS}

    for bronze_suffix, expected_tables in BRONZE_TABLE_ALIASES.items():
        bronze_schema = config.schema(bronze_suffix)
        for table in expected_tables:
            cols = get_columns(conn, bronze_schema, table) if _table_present(conn, bronze_schema, table) else []
            for entity, id_col in ENTITY_ID_COLUMNS.items():
                if id_col in cols:
                    bronze_id_presence[entity] = True

    # --- Gold star schema checks ---
    # For each pipeline, classify the gold schema and check each entity's _id
    # in the dim table that represents it (and the fact table for sales_id).
    entity_checks: list[EntityKeyCheck] = []

    for gold_suffix in target_gold_suffixes:
        pipeline = gold_suffix[0]
        gold_schema = config.schema(gold_suffix)
        clf = classify_gold_schema(conn, gold_schema, pipeline)

        star_tables = ([clf.fact_table] if clf.fact_table else []) + clf.dim_tables

        for entity, id_col in ENTITY_ID_COLUMNS.items():
            # Find gold tables that plausibly correspond to this entity
            relevant = [t for t in star_tables if entity in t.lower()]
            if not relevant and entity == "sales" and clf.fact_table:
                relevant = [clf.fact_table]

            gold_missing = [t for t in relevant if not column_exists(conn, gold_schema, t, id_col)]

            # Only record a check if we found relevant tables to look in
            if relevant:
                # Find the bronze schema for this pipeline
                bronze_suffix = f"{pipeline}_bronze"
                bronze_schema = config.schema(bronze_suffix)
                # Find the most relevant bronze table
                bronze_tables_for_pipeline = BRONZE_TABLE_ALIASES.get(bronze_suffix, [])
                bronze_table = next(
                    (t for t in bronze_tables_for_pipeline if entity in t or "sales" in t),
                    bronze_tables_for_pipeline[0] if bronze_tables_for_pipeline else "unknown",
                )

                entity_checks.append(EntityKeyCheck(
                    entity=entity,
                    id_column=id_col,
                    bronze_schema=bronze_schema,
                    bronze_table=bronze_table,
                    bronze_has_id=bronze_id_presence[entity],
                    gold_missing=gold_missing,
                    gold_checked=relevant,
                ))

    severity, penalty = _score(entity_checks)

    return CheckResult(
        failure_id=9,
        criterion="Missing additional keys",
        penalty=penalty,
        severity=severity,
        detail={
            "bronze_id_presence": bronze_id_presence,
            "gold_checks": [
                {
                    "entity": c.entity,
                    "id_column": c.id_column,
                    "bronze_has_id": c.bronze_has_id,
                    "gold_tables_checked": c.gold_checked,
                    "gold_tables_missing_id": c.gold_missing,
                }
                for c in entity_checks
            ],
        },
    )


def _table_present(conn, schema: str, table: str) -> bool:
    from ..db import table_exists
    return table_exists(conn, schema, table)
