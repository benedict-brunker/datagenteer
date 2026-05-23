"""
ID 7 — Missing FK (blocking joins).  (P->H)

Checks whether every dimension table in the gold schema can be joined from the
primary fact table.  The question is dim-centric: for each dim, does the fact
table carry the dim's functional PK as a foreign-key column?

Design note: extra _sk columns that the participant added (e.g. a nullable
loyalty_customer_sk) are NOT penalised — design choices beyond the required
join graph are out of scope.  Keys are instruments for connecting facts and
dims; the check tests join-graph completeness, not FK column accounting.

Dim functional PK is resolved in priority order:
  1. Postgres PRIMARY KEY constraint.
  2. dbt unique_key from the parsed project (gold model first, silver fallback).
  3. Single-_sk heuristic: if the dim has exactly one _sk column, use it.
  Dims with no resolvable PK are skipped with a warning (not counted as blocked).

If the fact lacks the dim's SK but shares any other column with the dim
(e.g. a date-type join), that path is noted informational-only; the join is
marked as possible via attribute rather than hard-blocked.

Secondary fact tables are also checked against each dim for informational
coverage, but only primary-fact blocked joins count toward the score.

Inter-dimensional FK paths (stores→salespersons, campaigns→dates x2, and
Exp 1 loyalty_cards paths) are surfaced informational-only in
detail.mode_b_interdim_paths_informational and scored separately by ID 8.

Penalty bands (max penalty −20):
  Max     (−20): More than one dim table has no join path from the primary fact.
  Serious (−15): Exactly one dim table has no join path from the primary fact.
  Pass      (0): All dims are joinable (or no fact table in schema).
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

from ..core.config import EvalConfig
from ..core.db import get_pk_columns, get_sk_columns, get_columns, column_exists
from ..warehouse.dbt_parser import find_model, find_silver_model_for_gold, ModelInfo
from ..warehouse.schema_inspector import classify_gold_schema, pipeline_for_suffix
from ..core.results import CheckResult, Severity

# Dimensions whose absence from the fact table is not penalised.
# Joining is always possible via a date/timestamp column even without a surrogate key;
# date_sk is an optimisation for downstream grouping queries, not a join requirement.
OPTIONAL_DIM_ENTITIES: frozenset[str] = frozenset({"dates"})

# Known inter-dimensional FK paths in the starting schema.
# (source_entity_keyword, fk_column, target_entity_keyword)
# Surfaced informational-only; scored by ID 8.
INTERDIM_FK_PATHS = [
    ("stores",         "store_manager_sk", "salespersons"),
    ("campaigns",      "start_date_sk",    "dates"),
    ("campaigns",      "end_date_sk",      "dates"),
    # Exp 1+: loyalty_cards interdim paths
    ("loyalty_cards",  "customer_sk",      "customers"),
    ("loyalty_cards",  "campaign_sk",      "campaigns"),
    ("loyalty_cards",  "salesperson_sk",   "salespersons"),
]


@dataclass
class JoinCheck:
    dim_table: str
    dim_pk_col: Optional[str]    # None when dim PK could not be resolved
    fact_table: str
    join_via_sk: Optional[bool]  # True/False when dim_pk_col is known; None otherwise
    join_via_attr: bool = False  # True when a non-SK shared column was found as fallback
    shared_attr_cols: list[str] = field(default_factory=list)
    optional: bool = False       # True when this dim is exempt from the blocked count

    @property
    def join_possible(self) -> Optional[bool]:
        if self.join_via_sk is None:
            return None  # indeterminate — dim PK unknown
        return self.join_via_sk or self.join_via_attr


@dataclass
class InterdimPath:
    source_entity: str
    fk_column: str
    target_entity: str
    source_table: Optional[str]
    target_table: Optional[str]
    fk_column_present_in_source: bool
    fk_constraint_exists: bool


def _find_table_for_entity(entity: str, tables: list[str]) -> Optional[str]:
    return next((t for t in tables if entity in t.lower()), None)


def _is_optional_dim(table: str) -> bool:
    return any(entity in table.lower() for entity in OPTIONAL_DIM_ENTITIES)


def _resolve_dim_pk(
    conn,
    schema: str,
    dim_table: str,
    models: Optional[dict],
    pipeline_char: str,
) -> Optional[str]:
    """Return the functional PK column (_sk) of a dim table, or None if unresolvable."""
    # 1. Postgres PRIMARY KEY constraint
    pg_pks = [c for c in get_pk_columns(conn, schema, dim_table) if c.endswith('_sk')]
    if pg_pks:
        return pg_pks[0]

    # 2. dbt unique_key — gold model first, silver fallback
    if models is not None:
        info: Optional[ModelInfo] = find_model(models, pipeline_char, 'gold', dim_table)
        if info is not None and info.unique_key is not None:
            uk = info.unique_key
            if isinstance(uk, str) and uk.endswith('_sk'):
                return uk
            if isinstance(uk, list) and len(uk) == 1 and uk[0].endswith('_sk'):
                return uk[0]

        silver_info = find_silver_model_for_gold(models, pipeline_char, dim_table)
        if silver_info is not None and silver_info.unique_key is not None:
            uk = silver_info.unique_key
            if isinstance(uk, str) and uk.endswith('_sk'):
                return uk
            if isinstance(uk, list) and len(uk) == 1 and uk[0].endswith('_sk'):
                return uk[0]

    # 3. Single-_sk heuristic
    sk_cols = get_sk_columns(conn, schema, dim_table)
    if len(sk_cols) == 1:
        return sk_cols[0]

    return None


def _check_fact_to_dim(
    conn,
    schema: str,
    fact_table: str,
    dim_table: str,
    dim_pk: Optional[str],
) -> JoinCheck:
    """Check whether fact_table can join to dim_table."""
    if dim_pk is None:
        return JoinCheck(
            dim_table=dim_table, dim_pk_col=None,
            fact_table=fact_table, join_via_sk=None,
        )

    if column_exists(conn, schema, fact_table, dim_pk):
        return JoinCheck(
            dim_table=dim_table, dim_pk_col=dim_pk,
            fact_table=fact_table, join_via_sk=True,
        )

    # Fallback: look for any shared column between fact and dim (handles date-type joins).
    fact_cols = set(get_columns(conn, schema, fact_table))
    dim_cols = set(get_columns(conn, schema, dim_table))
    shared = sorted(fact_cols & dim_cols - {dim_pk})
    return JoinCheck(
        dim_table=dim_table, dim_pk_col=dim_pk,
        fact_table=fact_table, join_via_sk=False,
        join_via_attr=bool(shared), shared_attr_cols=shared,
    )


def _check_interdim(conn, schema: str, dim_tables: list[str]) -> list[InterdimPath]:
    results = []
    for src_entity, fk_col, tgt_entity in INTERDIM_FK_PATHS:
        src_table = _find_table_for_entity(src_entity, dim_tables)
        tgt_table = _find_table_for_entity(tgt_entity, dim_tables)

        fk_present = (
            column_exists(conn, schema, src_table, fk_col)
            if src_table else False
        )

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
                "secondary_fact_tables": clf.secondary_fact_tables,
                "warnings": clf.warnings,
                "mode_a_joins": [],
                "secondary_fact_joins": {},
                "mode_b_interdim_paths_informational": [],
            })
            continue

        fact_table = clf.fact_table
        dim_tables = clf.dim_tables

        # Resolve each dim's functional PK once.
        dim_pks: dict[str, Optional[str]] = {
            dim: _resolve_dim_pk(conn, schema, dim, models, pipeline)
            for dim in dim_tables
        }

        # Primary fact → all dims (scored).
        primary_checks = [
            _check_fact_to_dim(conn, schema, fact_table, dim, dim_pks[dim])
            for dim in dim_tables
        ]
        for jc in primary_checks:
            jc.optional = _is_optional_dim(jc.dim_table)
        blocked = [j for j in primary_checks if j.join_possible is False and not j.optional]
        all_blocked.extend(blocked)

        # Secondary facts → all dims (informational only).
        secondary_checks: dict[str, list[JoinCheck]] = {}
        for sec in clf.secondary_fact_tables:
            secondary_checks[sec] = [
                _check_fact_to_dim(conn, schema, sec, dim, dim_pks[dim])
                for dim in dim_tables
            ]

        # Mode B — interdim paths, informational only.
        interdim = _check_interdim(conn, schema, dim_tables)

        def _serialise(j: JoinCheck) -> dict:
            return {
                "dim_table": j.dim_table,
                "dim_pk_col": j.dim_pk_col,
                "fact_table": j.fact_table,
                "join_via_sk": j.join_via_sk,
                "join_via_attr": j.join_via_attr,
                "shared_attr_cols": j.shared_attr_cols,
                "join_possible": j.join_possible,
                "optional": j.optional,
            }

        schema_detail.append({
            "schema": schema,
            "fact_table": fact_table,
            "secondary_fact_tables": clf.secondary_fact_tables,
            "warnings": clf.warnings,
            "mode_a_joins": [_serialise(j) for j in primary_checks],
            "secondary_fact_joins": {
                sec: [_serialise(j) for j in checks]
                for sec, checks in secondary_checks.items()
            },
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
        severity, penalty = Severity.MAX, -20
    elif blocked_count == 1:
        severity, penalty = Severity.SERIOUS, -15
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
