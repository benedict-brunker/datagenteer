"""
ID 7 — Missing FK (blocking joins).  (P->H)

Checks whether every foreign-key surrogate column (_sk) in the fact table has a
corresponding dimension table in the gold schema that carries that column.  If
the column is absent from every dim table, the join is blocked — no JOIN is
possible regardless of SQL written.

Inter-dimensional FK paths (stores->salespersons, campaigns->dates x2) are
surfaced informational-only in 'detail.mode_b_interdim_paths_informational'.
They are scored separately by ID 8.

Scoring (blocked fact->dim joins):
  Max     (-35): More than one blocked join.
  Serious (-30): Exactly one blocked join.
  Pass      (0): No blocked joins found (or no fact table in schema). -> this is penalized elsewhere.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from ..core.config import EvalConfig
from ..core.db import get_pk_columns, get_sk_columns, column_exists
from ..warehouse.dbt_parser import find_model, find_silver_model_for_gold, ModelInfo
from ..warehouse.schema_inspector import classify_gold_schema, pipeline_for_suffix
from ..core.results import CheckResult, Severity

# Known inter-dimensional FK paths in the starting schema.
# (source_entity_keyword, fk_column, target_entity_keyword)
# Surfaced informational-only until Mode B is scored.
INTERDIM_FK_PATHS = [
    ("stores",         "store_manager_sk", "salespersons"),
    ("campaigns",      "start_date_sk",    "dates"),
    ("campaigns",      "end_date_sk",      "dates"),
    # Exp 1+: loyalty_cards interdim paths (informational signal only; scored by ID 8)
    ("loyalty_cards",  "customer_sk",      "customers"),
    ("loyalty_cards",  "campaign_sk",      "campaigns"),
    ("loyalty_cards",  "salesperson_sk",   "salespersons"),
]


@dataclass
class JoinCheck:
    fk_column: str              # _sk column in the fact table
    dim_table: Optional[str]    # dim table where it was found as PK, or None
    join_possible: bool         # column exists in at least one dim table


@dataclass
class InterdimPath:
    source_entity: str
    fk_column: str
    target_entity: str
    source_table: Optional[str]
    target_table: Optional[str]
    fk_column_present_in_source: bool
    fk_constraint_exists: bool  # postgres FK constraint


def _find_table_for_entity(entity: str, tables: list[str]) -> Optional[str]:
    return next((t for t in tables if entity in t.lower()), None)


def _resolve_fact_own_pk(
    fact_table: str,
    schema: str,
    conn,
    models: Optional[dict],
    pipeline_char: str,
) -> set[str]:
    """Return the set of _sk column names that are the fact's own PK (not FKs to dims).

    Resolution order (most to least canonical):
    1. Postgres PRIMARY KEY constraint.
    2. dbt unique_key (single-column only; multi-column unique_key is ambiguous
       and falls through — it may represent composite FK grain, not a surrogate PK).
    3. Name-matching inference: strip fact_/fct_/f_ prefix, append _sk.
       Prints an ASSUMPTION note to stdout so the evaluator can verify.
    """
    # 1. Postgres constraint
    pg_pk = {c for c in get_pk_columns(conn, schema, fact_table) if c.endswith('_sk')}
    if pg_pk:
        return pg_pk

    # 2. dbt unique_key — gold model first, silver fallback
    if models is not None:
        info: Optional[ModelInfo] = find_model(models, pipeline_char, 'gold', fact_table)
        if info is not None and info.unique_key is not None:
            uk = info.unique_key
            if isinstance(uk, str):
                return {uk}
            if isinstance(uk, list) and len(uk) == 1:
                return {uk[0]}

        # Silver fallback: unique_key declared on silver propagates to gold.
        silver_info = find_silver_model_for_gold(models, pipeline_char, fact_table)
        if silver_info is not None and silver_info.unique_key is not None:
            uk = silver_info.unique_key
            if isinstance(uk, str):
                return {uk}
            if isinstance(uk, list) and len(uk) == 1:
                return {uk[0]}

    # 3. Name-matching inference
    stem = fact_table.lower()
    for prefix in ('fact_', 'fct_', 'f_'):
        if stem.startswith(prefix):
            stem = stem[len(prefix):]
            break
    inferred = f"{stem}_sk"
    if column_exists(conn, schema, fact_table, inferred):
        print(
            f"  ASSUMPTION [{schema}.{fact_table}]: own PK inferred as '{inferred}' "
            f"(no postgres constraint or dbt unique_key found — name-matching fallback). "
            f"Verify this is correct."
        )
        return {inferred}

    return set()


def _check_interdim(conn, schema: str, dim_tables: list[str]) -> list[InterdimPath]:
    from ..core.db import get_columns
    results = []
    for src_entity, fk_col, tgt_entity in INTERDIM_FK_PATHS:
        src_table = _find_table_for_entity(src_entity, dim_tables)
        tgt_table = _find_table_for_entity(tgt_entity, dim_tables)

        fk_present = (
            column_exists(conn, schema, src_table, fk_col)
            if src_table else False
        )

        # Check for postgres FK constraint (rare in dbt projects)
        fk_constraint = False
        if src_table and tgt_table and fk_present:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM information_schema.referential_constraints rc
                        JOIN information_schema.key_column_usage kcu
                          ON rc.constraint_name = kcu.constraint_name
                         AND kcu.table_schema   = %s
                         AND kcu.table_name     = %s
                         AND kcu.column_name    = %s
                    )
                    """,
                    (schema, src_table, fk_col),
                )
                fk_constraint = bool(cur.fetchone()[0])

        results.append(InterdimPath(
            source_entity=src_entity,
            fk_column=fk_col,
            target_entity=tgt_entity,
            source_table=src_table,
            target_table=tgt_table,
            fk_column_present_in_source=fk_present,
            fk_constraint_exists=fk_constraint,
        ))
    return results


def run(
    config: EvalConfig,
    conn,
    models: Optional[dict] = None,
    pipelines: Optional[list[str]] = None,
    fact_table_overrides: Optional[dict[str, str]] = None,
) -> CheckResult:
    target_suffixes = pipelines or ['d_gold', 'n_gold']
    overrides = fact_table_overrides or {}

    all_blocked: list[JoinCheck] = []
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
                "mode_a_joins": [],
                "mode_b_interdim_paths": [],
            })
            continue

        fact_table = clf.fact_table
        dim_tables = clf.dim_tables

        # Build {sk_col: dim_table} from dim table PK columns
        dim_pk_map: dict[str, str] = {}
        for dim in dim_tables:
            for pk_col in get_pk_columns(conn, schema, dim):
                if pk_col.endswith('_sk'):
                    dim_pk_map[pk_col] = dim

        def _fk_joins_for_table(tbl: str) -> list[JoinCheck]:
            own_pk = _resolve_fact_own_pk(tbl, schema, conn, models, pipeline)
            sk_cols = get_sk_columns(conn, schema, tbl)
            checks = []
            for fk_col in (c for c in sk_cols if c not in own_pk):
                if fk_col in dim_pk_map:
                    checks.append(JoinCheck(fk_column=fk_col, dim_table=dim_pk_map[fk_col], join_possible=True))
                else:
                    found_in = next(
                        (d for d in dim_tables if column_exists(conn, schema, d, fk_col)), None
                    )
                    checks.append(JoinCheck(fk_column=fk_col, dim_table=found_in, join_possible=found_in is not None))
            return checks

        join_checks = _fk_joins_for_table(fact_table)

        # Also check FK coverage of secondary fact tables (e.g. loyalty_card_events).
        secondary_join_checks: dict[str, list[JoinCheck]] = {}
        for sec_table in clf.secondary_fact_tables:
            sec_checks = _fk_joins_for_table(sec_table)
            secondary_join_checks[sec_table] = sec_checks
            join_checks.extend(sec_checks)

        blocked = [j for j in join_checks if not j.join_possible]
        all_blocked.extend(blocked)

        # Mode B — informational only
        interdim = _check_interdim(conn, schema, dim_tables)

        schema_detail.append({
            "schema": schema,
            "fact_table": fact_table,
            "secondary_fact_tables": clf.secondary_fact_tables,
            "warnings": clf.warnings,
            "mode_a_joins": [
                {
                    "fk_column": j.fk_column,
                    "dim_table": j.dim_table,
                    "join_possible": j.join_possible,
                }
                for j in join_checks
            ],
            "mode_b_interdim_paths_informational": [
                {
                    "path": f"{p.source_entity}.{p.fk_column} -> {p.target_entity}",
                    "source_table": p.source_table,
                    "target_table": p.target_table,
                    "fk_column_present": p.fk_column_present_in_source,
                    "fk_constraint_exists": p.fk_constraint_exists,
                }
                for p in interdim
            ],
        })

    blocked_count = len(all_blocked)
    if blocked_count > 1:
        severity, penalty = Severity.MAX, -35
    elif blocked_count == 1:
        severity, penalty = Severity.SERIOUS, -30
    else:
        severity, penalty = Severity.NONE, 0

    return CheckResult(
        failure_id=7,
        criterion="Missing FK (blocking joins)",
        penalty=penalty,
        severity=severity,
        detail={
            "blocked_joins_count": blocked_count,
            "schemas": schema_detail,
        },
    )
