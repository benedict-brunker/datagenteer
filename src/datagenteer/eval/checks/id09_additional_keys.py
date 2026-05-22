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
  Max     (-15): _id column(s) absent from bronze (data loss at the first
                 layer), OR absent from silver when bronze is unavailable,
                 AND also absent from all gold star tables (truly
                 unrecoverable).  If the key is present in gold despite being
                 absent from bronze/silver, the gold-miss logic applies
                 instead (see below).
  Serious (-10): Present in bronze/silver (or gold fallback) but absent from
                 ALL gold star tables.
  Moderate (-5): Present in bronze/silver; more than one gold star table is
                 missing its _id column.
  Minor    (-1): Present in bronze/silver; exactly one gold star table is
                 missing its _id column.
  Pass      (0): All expected _id columns present throughout.

When the bronze dev schemas are not present in the database, the check falls
back to the silver schemas as the effective base layer.  If keys are confirmed
there, gold-miss logic applies as normal.  The detail dict records
bronze_available=False so the report can note the fallback.

Scoring uses the worst band across all entities checked.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

from ..core.config import EvalConfig
from ..core.db import column_exists, list_tables, get_columns
from ..warehouse.schema_inspector import classify_gold_schema, KNOWN_DIM_ENTITIES, pipeline_for_suffix
from ..core.results import CheckResult, Severity

# Entities with known _id columns.  Update when new entities are added.
# Key = entity keyword (matches KNOWN_DIM_ENTITIES), value = _id column name.
ENTITY_ID_COLUMNS: dict[str, str] = {
    "customers":      "customer_id",
    "products":       "product_id",
    "stores":         "store_id",
    "salespersons":   "salesperson_id",
    "campaigns":      "campaign_id",
    "sales":          "sales_id",         # fact table entity
    "loyalty_cards":  "loyalty_card_id",  # Exp 1+
}
# 'dates' intentionally excluded — no _id key in this schema.

# Bronze dev schema table aliases on the starting (main) branch.
BRONZE_TABLE_ALIASES: dict[str, list[str]] = {
    "d_bronze": ["sales_denormalized"],           # carries sales_id + all dim _ids
    "n_bronze": ["sales", "campaigns", "customers",
                 "products", "salespersons", "stores"],
}

# Exp 1+: single unified pipeline (no n_/d_ prefix); includes loyalty card sources.
EXP1_BRONZE_TABLE_ALIASES: dict[str, list[str]] = {
    "bronze": ["sales", "campaigns", "customers", "dates",
               "products", "salespersons", "stores",
               "loyalty_cards", "loyalty_card_events"],
}


def _key_recoverable_from_gold(c: "EntityKeyCheck") -> bool:
    """True if the _id column is present in at least one relevant gold star table."""
    return bool(c.gold_checked) and len(c.gold_missing) < len(c.gold_checked)


def _entity_for_table(table_name: str) -> Optional[str]:
    """Return the entity keyword for a table name, or None if unrecognised."""
    lower = table_name.lower()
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
    bronze_available: bool          # False when the bronze table was not found in DB
    silver_has_id: Optional[bool]   # None when bronze was available (silver not checked)
    gold_missing: list[str] = field(default_factory=list)
    gold_checked: list[str] = field(default_factory=list)


def _score(checks: list[EntityKeyCheck], bronze_available: bool) -> tuple[Severity, int]:
    if not checks:
        return Severity.NONE, 0

    if not bronze_available:
        # Score against silver as the effective base layer.
        # silver_has_id=False means the column was absent from every silver table found.
        # Only escalate to MAX when the key is also absent from all gold star tables
        # (truly unrecoverable).  If the key is present in gold the participant still
        # has access to it — poor ingestion design is penalised by ID32 instead.
        truly_lost = [c for c in checks if c.silver_has_id is False and not _key_recoverable_from_gold(c)]
        if truly_lost:
            return Severity.MAX, -15
        # Keys confirmed in silver — apply normal gold-miss logic.
        total_gold_missing = sum(len(c.gold_missing) for c in checks)
        total_gold_checked = sum(len(c.gold_checked) for c in checks)
        if total_gold_missing == 0:
            return Severity.NONE, 0
        if total_gold_missing == total_gold_checked:
            return Severity.SERIOUS, -10
        if total_gold_missing > 1:
            return Severity.MODERATE, -5
        return Severity.MINOR, -1

    # Normal scoring against bronze.
    # Only MAX when the key is absent from bronze AND from all gold star tables.
    truly_lost = [c for c in checks if not c.bronze_has_id and not _key_recoverable_from_gold(c)]
    if truly_lost:
        return Severity.MAX, -15

    total_gold_missing = sum(len(c.gold_missing) for c in checks)
    total_gold_checked = sum(len(c.gold_checked) for c in checks)

    if total_gold_missing == 0:
        return Severity.NONE, 0
    if total_gold_missing == total_gold_checked:
        return Severity.SERIOUS, -10
    if total_gold_missing > 1:
        return Severity.MODERATE, -5
    return Severity.MINOR, -1


def run(
    config: EvalConfig,
    conn,
    pipelines: Optional[list[str]] = None,
    bronze_aliases: Optional[dict[str, list[str]]] = None,
) -> CheckResult:
    """
    Args:
        pipelines: gold schema suffixes to check (default: both d_gold and n_gold).
                   Bronze/silver schemas are always checked regardless of this argument.
        bronze_aliases: override for BRONZE_TABLE_ALIASES; pass EXP1_BRONZE_TABLE_ALIASES
                        for Experiment 1 (single unified pipeline).
    """
    target_gold_suffixes = pipelines or ['d_gold', 'n_gold']
    active_bronze_aliases = bronze_aliases if bronze_aliases is not None else BRONZE_TABLE_ALIASES

    # --- Bronze dev schema checks ---
    bronze_id_presence: dict[str, bool] = {entity: False for entity in ENTITY_ID_COLUMNS}
    bronze_tables_found = 0

    for bronze_suffix, expected_tables in active_bronze_aliases.items():
        bronze_schema = config.schema(bronze_suffix)
        for table in expected_tables:
            if _table_present(conn, bronze_schema, table):
                bronze_tables_found += 1
                cols = get_columns(conn, bronze_schema, table)
                for entity, id_col in ENTITY_ID_COLUMNS.items():
                    if id_col in cols:
                        bronze_id_presence[entity] = True

    bronze_available = bronze_tables_found > 0

    # --- Silver fallback (only when bronze schemas are absent from DB) ---
    silver_id_presence: dict[str, bool] = {entity: False for entity in ENTITY_ID_COLUMNS}
    if not bronze_available:
        for gold_suffix in target_gold_suffixes:
            silver_suffix = gold_suffix.replace("gold", "silver")
            silver_schema = config.schema(silver_suffix)
            for table in list_tables(conn, silver_schema):
                cols = get_columns(conn, silver_schema, table)
                for entity, id_col in ENTITY_ID_COLUMNS.items():
                    if id_col in cols:
                        silver_id_presence[entity] = True

    # --- Gold star schema checks ---
    entity_checks: list[EntityKeyCheck] = []

    for gold_suffix in target_gold_suffixes:
        pipeline = pipeline_for_suffix(gold_suffix)
        gold_schema = config.schema(gold_suffix)
        clf = classify_gold_schema(conn, gold_schema, pipeline)

        star_tables = ([clf.fact_table] if clf.fact_table else []) + clf.dim_tables

        for entity, id_col in ENTITY_ID_COLUMNS.items():
            if entity == "sales":
                # Use the auto-discovered fact table directly; substring matching
                # would incorrectly pick up dimension tables like 'salespersons'.
                relevant = [clf.fact_table] if clf.fact_table else []
            else:
                relevant = [t for t in star_tables if entity in t.lower()]

            gold_missing = [t for t in relevant if not column_exists(conn, gold_schema, t, id_col)]

            if relevant:
                bronze_suffix_for_pipeline = gold_suffix.replace("gold", "bronze")
                bronze_schema_for_entity = config.schema(bronze_suffix_for_pipeline)
                bronze_tables_for_pipeline = active_bronze_aliases.get(bronze_suffix_for_pipeline, [])
                bronze_table = next(
                    (t for t in bronze_tables_for_pipeline if entity in t or "sales" in t),
                    bronze_tables_for_pipeline[0] if bronze_tables_for_pipeline else "unknown",
                )

                entity_checks.append(EntityKeyCheck(
                    entity=entity,
                    id_column=id_col,
                    bronze_schema=bronze_schema_for_entity,
                    bronze_table=bronze_table,
                    bronze_has_id=bronze_id_presence[entity],
                    bronze_available=bronze_available,
                    silver_has_id=silver_id_presence[entity] if not bronze_available else None,
                    gold_missing=gold_missing,
                    gold_checked=relevant,
                ))

    severity, penalty = _score(entity_checks, bronze_available)

    detail: dict = {
        "bronze_available": bronze_available,
        "bronze_id_presence": bronze_id_presence,
        "gold_checks": [
            {
                "entity": c.entity,
                "id_column": c.id_column,
                "bronze_has_id": c.bronze_has_id,
                "bronze_available": c.bronze_available,
                "silver_has_id": c.silver_has_id,
                "gold_tables_checked": c.gold_checked,
                "gold_tables_missing_id": c.gold_missing,
                # True when the key was absent from bronze/silver but recovered from gold.
                # Indicates poor ingestion design (scored by ID32) rather than data loss.
                "recovered_from_gold": (
                    (not c.bronze_has_id or c.silver_has_id is False)
                    and _key_recoverable_from_gold(c)
                ),
            }
            for c in entity_checks
        ],
    }
    if not bronze_available:
        detail["silver_checks"] = [
            {"entity": entity, "id_column": id_col, "silver_has_id": silver_id_presence[entity]}
            for entity, id_col in ENTITY_ID_COLUMNS.items()
        ]

    return CheckResult(
        failure_id=9,
        criterion="Missing additional keys",
        penalty=penalty,
        severity=severity,
        detail=detail,
    )


def _table_present(conn, schema: str, table: str) -> bool:
    from ..core.db import table_exists
    return table_exists(conn, schema, table)
