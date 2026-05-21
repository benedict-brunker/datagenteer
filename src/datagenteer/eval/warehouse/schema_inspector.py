"""
Classify gold-layer relations as fact, dim, or unclassified.

Used by checks that need to operate over the full star schema structure rather
than a single known table name.

Dimension discovery uses three fallbacks in order:
  1. Relation name starts with 'dim_'
  2. Relation name contains one of the KNOWN_DIM_ENTITIES strings
  3. Interactive user prompt (only if prompt_user=True)

Any relation in the gold schema that is neither the fact table nor classifiable
as a dimension is 'unclassified' — likely a mart view or a sign of poor schema
organisation (feeds ID 24 scoring).
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

from ..core.db import list_tables, find_fact_table_candidates

# Update this set when the warehouse adds new dimension entities.
KNOWN_DIM_ENTITIES: frozenset[str] = frozenset({
    "customers", "products", "stores", "salespersons", "campaigns", "dates",
    "loyalty_cards", "loyalty",
})

# Maps gold schema suffix → pipeline key used in the models dict.
# 'suffix[0]' was a shortcut that breaks when the suffix doesn't start with 'd'/'n'.
_SUFFIX_PIPELINE: dict[str, str] = {
    "d_gold": "d",
    "n_gold": "n",
    "gold":   "n",   # Exp 1+: single pipeline, treated as normalised
}


def pipeline_for_suffix(suffix: str) -> str:
    """Return the models-dict pipeline key ('d' or 'n') for a gold schema suffix."""
    return _SUFFIX_PIPELINE.get(suffix, suffix[0])


@dataclass
class GoldClassification:
    schema: str
    pipeline: str                  # 'd' or 'n'
    fact_table: Optional[str]
    secondary_fact_tables: list[str]   # event-grain facts (name contains "event")
    dim_tables: list[str]
    unclassified: list[str]
    warnings: list[str] = field(default_factory=list)


def _is_dim(name: str) -> bool:
    if name.startswith('dim_'):
        return True
    lower = name.lower()
    return any(entity in lower for entity in KNOWN_DIM_ENTITIES)


def _mart_postgres_names(models: dict, pipeline: str) -> frozenset[str]:
    """Return the set of postgres relation names that are mart-sublayer models."""
    return frozenset(
        postgres_name
        for (pip, lyr, postgres_name), info in models.items()
        if pip == pipeline and lyr == "gold" and getattr(info, "sublayer", None) == "mart"
    )


def classify_gold_schema(
    conn,
    schema: str,
    pipeline: str,
    fact_table_override: Optional[str] = None,
    *,
    models: Optional[dict] = None,
    prompt_user: bool = False,
) -> GoldClassification:
    """
    Classify all relations in a gold schema.

    Args:
        conn: open psycopg2 connection.
        schema: postgres schema name, e.g. 'agt_ws_d_gold'.
        pipeline: 'd' or 'n'.
        fact_table_override: if provided, use this as the fact table name
            instead of auto-discovering.
        prompt_user: if True, ask interactively for any unclassified relation.
    """
    all_tables = list_tables(conn, schema)
    warnings: list[str] = []

    # Identify fact table.
    if fact_table_override:
        if fact_table_override in all_tables:
            fact_table: Optional[str] = fact_table_override
        else:
            fact_table = None
            warnings.append(
                f"Overridden fact table '{fact_table_override}' not found in {schema}."
            )
    else:
        candidates = find_fact_table_candidates(conn, schema)
        fact_table = candidates[0][0] if candidates else None
        if fact_table is None:
            warnings.append(f"No fact table found in {schema} (no relation has >= 2 _sk columns).")

    # Classify remaining relations.
    mart_names = _mart_postgres_names(models, pipeline) if models else frozenset()
    secondary_facts: list[str] = []
    dims: list[str] = []
    unclassified: list[str] = []

    for table in all_tables:
        if table == fact_table:
            continue
        if "event" in table.lower():
            # Event tables are always facts in dimensional modelling; classify
            # them as secondary fact tables rather than dims or unclassified.
            secondary_facts.append(table)
        elif _is_dim(table):
            dims.append(table)
        elif table in mart_names:
            pass  # mart view — correctly placed, handled by ID 27
        elif prompt_user:
            answer = input(
                f"\nRelation '{schema}.{table}' is unclassified. "
                "Is it a dimension table? [y/n]: "
            ).strip().lower()
            if answer == 'y':
                dims.append(table)
            else:
                unclassified.append(table)
        else:
            unclassified.append(table)

    if secondary_facts:
        warnings.append(
            f"Secondary fact tables detected in {schema}: {secondary_facts}. "
            "These are evaluated for duplicates and PK integrity alongside the primary fact table."
        )

    if unclassified:
        warnings.append(
            f"Unclassified relations in {schema}: {unclassified}. "
            "These may be mart views or indicate naming convention issues (see ID 25)."
        )

    return GoldClassification(
        schema=schema,
        pipeline=pipeline,
        fact_table=fact_table,
        secondary_fact_tables=sorted(secondary_facts),
        dim_tables=sorted(dims),
        unclassified=sorted(unclassified),
        warnings=warnings,
    )
