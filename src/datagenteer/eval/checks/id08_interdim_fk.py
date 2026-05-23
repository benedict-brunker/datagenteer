"""
ID 8 — Missing interdimensional FK. (P->H)

For each experiment, certain joins between dimension tables should be possible.
This check evaluates whether those paths remain viable after refactoring and
how reliable the join keys are.

Five signals are computed per path and surfaced to the human evaluator:
  1. Intended FK column presence (is the original _sk column still there?)
  2. Best available join column and its type (sk / id / date / attribute / none)
  3. Whether the join column is unique in the target (key quality)
  4. Referential integrity % (source values that match target)
  5. Row delta (inner join row count vs source row count)

Scoring:
  Max      (-30): More than one path is completely blocked
  Serious  (-25): Exactly one path is completely blocked
  Moderate (-15): All paths joinable but ≥1 only via a brittle attribute (e.g. a name)
  Pass       (0): All paths use good join keys (SK, unique ID, or natural date)

Join paths are configured per-experiment. Default: Experiment 0 paths.
Pass custom paths via the `interdim_paths` argument to run().
"""

from __future__ import annotations
import time
from typing import Optional

from ..core.config import EvalConfig
from ..core.db import (
    column_exists,
    column_unique_nonnull,
    get_column_types,
    referential_integrity_pct,
    join_row_delta,
)
from ..warehouse.schema_inspector import classify_gold_schema, pipeline_for_suffix
from ..core.results import CheckResult, Severity


_DATE_TYPES = frozenset({
    "date", "timestamp", "timestamp without time zone",
    "timestamp with time zone",
})

# Experiment 0 interdimensional join paths.
# fk_column:  the intended FK column in the source dim (what the original design uses)
# target_pk:  the expected join target column in the target dim
DEFAULT_INTERDIM_PATHS: list[dict] = [
    {
        "source_entity": "stores",
        "fk_column":     "store_manager_sk",
        "target_entity": "salespersons",
        "target_pk":     "salesperson_sk",
    },
    {
        "source_entity": "campaigns",
        "fk_column":     "start_date_sk",
        "target_entity": "dates",
        "target_pk":     "date_sk",
    },
    {
        "source_entity": "campaigns",
        "fk_column":     "end_date_sk",
        "target_entity": "dates",
        "target_pk":     "date_sk",
    },
]

# Experiment 1+: adds loyalty_cards → customers/campaigns/salespersons paths.
# loyalty_cards.sales_sk is intentionally excluded — it references a fact table.
EXP1_INTERDIM_PATHS: list[dict] = DEFAULT_INTERDIM_PATHS + [
    {
        "source_entity": "loyalty_cards",
        "fk_column":     "customer_sk",
        "target_entity": "customers",
        "target_pk":     "customer_sk",
    },
    {
        "source_entity": "loyalty_cards",
        "fk_column":     "campaign_sk",
        "target_entity": "campaigns",
        "target_pk":     "campaign_sk",
    },
    {
        "source_entity": "loyalty_cards",
        "fk_column":     "salesperson_sk",
        "target_entity": "salespersons",
        "target_pk":     "salesperson_sk",
    },
]


def _classify_col(col_name: str, data_type: str) -> str:
    if col_name.endswith("_sk"):
        return "sk"
    if col_name.endswith("_id"):
        return "id"
    if data_type.lower() in _DATE_TYPES:
        return "date"
    return "attribute"


def _find_table(entity: str, tables: list[str]) -> Optional[str]:
    return next((t for t in tables if entity.lower() in t.lower()), None)


_TYPE_RANK = {"sk": 0, "id": 1, "date": 2, "attribute": 3}


def _eval_path(conn, schema: str, path: dict, dim_tables: list[str]) -> dict:
    src_entity = path["source_entity"]
    tgt_entity = path["target_entity"]
    fk_col     = path["fk_column"]
    tgt_pk     = path.get("target_pk")

    src_table = _find_table(src_entity, dim_tables)
    tgt_table = _find_table(tgt_entity, dim_tables)

    out: dict = {
        "path":                f"{src_entity}.{fk_col} → {tgt_entity}",
        "source_entity":       src_entity,
        "target_entity":       tgt_entity,
        "source_table":        src_table,
        "target_table":        tgt_table,
        "intended_fk":         fk_col,
        "intended_fk_present": False,
        "join_column":         None,
        "join_col_type":       None,
        "target_col_unique":   None,
        "ri_pct":              None,
        "row_delta":           None,
        "verdict":             "blocked",
    }

    if src_table is None:
        out["verdict"] = "no_source"
        print(f"  [ID 8]   {src_entity} → {tgt_entity}: source table not found "
              f"(keyword '{src_entity}' matched nothing in {dim_tables})")
        return out
    if tgt_table is None:
        out["verdict"] = "no_target"
        print(f"  [ID 8]   {src_entity} → {tgt_entity}: target table not found "
              f"(keyword '{tgt_entity}' matched nothing in {dim_tables})")
        return out

    intended_present = column_exists(conn, schema, src_table, fk_col)
    out["intended_fk_present"] = intended_present

    if intended_present:
        out["join_column"]   = fk_col
        out["join_col_type"] = "sk"
        out["verdict"]       = "ok_sk"
        # Compute signals against the target PK if configured
        t_uniq = t_ri = t_delta = 0.0
        if tgt_pk and column_exists(conn, schema, tgt_table, tgt_pk):
            t = time.perf_counter()
            out["target_col_unique"] = column_unique_nonnull(conn, schema, tgt_table, tgt_pk)
            t_uniq = time.perf_counter() - t

            t = time.perf_counter()
            out["ri_pct"] = referential_integrity_pct(
                conn, schema, src_table, fk_col, schema, tgt_table, tgt_pk)
            t_ri = time.perf_counter() - t

            t = time.perf_counter()
            out["row_delta"] = join_row_delta(
                conn, schema, src_table, fk_col, schema, tgt_table, tgt_pk)
            t_delta = time.perf_counter() - t
        ri_str = f"{out['ri_pct']:.1f}%" if out["ri_pct"] is not None else "N/A"
        print(f"  [ID 8]   {src_entity}.{fk_col} → {tgt_entity}: "
              f"intended FK present. RI={ri_str} row_delta={out['row_delta']}"
              f"  [uniq={t_uniq:.2f}s ri={t_ri:.2f}s delta={t_delta:.2f}s]")
        return out

    # Intended FK absent — look for shared column names between source and target
    src_types = get_column_types(conn, schema, src_table)
    tgt_types = get_column_types(conn, schema, tgt_table)
    shared = [(col, src_types[col]) for col in src_types if col in tgt_types]

    print(f"  [ID 8]   {src_entity}.{fk_col} → {tgt_entity}: intended FK absent. "
          f"Shared columns with target: {[c for c, _ in shared] or 'none'}")

    if not shared:
        out["verdict"] = "blocked"
        return out

    # Pick the best available join column by type priority: sk > id > date > attribute
    best_col, best_type = min(shared, key=lambda x: _TYPE_RANK[_classify_col(x[0], x[1])])
    best_type = _classify_col(best_col, best_type)

    out["join_column"]   = best_col
    out["join_col_type"] = best_type
    tgt_unique = column_unique_nonnull(conn, schema, tgt_table, best_col)
    out["target_col_unique"] = tgt_unique
    out["ri_pct"]   = referential_integrity_pct(
        conn, schema, src_table, best_col, schema, tgt_table, best_col)
    out["row_delta"] = join_row_delta(
        conn, schema, src_table, best_col, schema, tgt_table, best_col)

    if best_type == "sk":
        out["verdict"] = "ok_alt_sk"
    elif best_type == "id":
        out["verdict"] = "ok_id" if tgt_unique else "brittle"
    elif best_type == "date":
        out["verdict"] = "ok_date"
    else:
        out["verdict"] = "brittle"

    ri_str = f"{out['ri_pct']:.1f}%" if out["ri_pct"] is not None else "N/A"
    print(f"  [ID 8]   {src_entity}.{fk_col} → {tgt_entity}: "
          f"alt column '{best_col}' (type={best_type}, verdict={out['verdict']}, ri={ri_str})")
    return out


def run(
    config: EvalConfig,
    conn,
    models=None,
    pipelines: Optional[list[str]] = None,
    interdim_paths: Optional[list[dict]] = None,
    fact_table_overrides: Optional[dict[str, str]] = None,
) -> CheckResult:
    paths = interdim_paths if interdim_paths is not None else DEFAULT_INTERDIM_PATHS
    target_suffixes = pipelines or ["d_gold", "n_gold"]
    overrides = fact_table_overrides or {}

    schema_detail: list[dict] = []
    all_path_results: list[dict] = []

    for suffix in target_suffixes:
        pipeline = pipeline_for_suffix(suffix)
        schema = config.schema(suffix)
        clf = classify_gold_schema(
            conn, schema, pipeline,
            fact_table_override=overrides.get(suffix),
            models=models,
        )

        if not clf.dim_tables:
            schema_detail.append({
                "schema": schema,
                "warnings": clf.warnings + ["No dim tables found — skipping interdim FK check"],
                "paths": [],
            })
            continue

        print(f"\n[ID 8] Evaluating interdim FK paths in {schema}")
        path_results = [_eval_path(conn, schema, p, clf.dim_tables) for p in paths]
        all_path_results.extend(path_results)

        schema_detail.append({
            "schema":   schema,
            "warnings": clf.warnings,
            "paths":    path_results,
        })

    blocked = [p for p in all_path_results
               if p["verdict"] in ("blocked", "no_source", "no_target")]
    brittle = [p for p in all_path_results if p["verdict"] == "brittle"]

    blocked_count = len(blocked)
    brittle_count = len(brittle)

    if blocked_count > 1:
        severity, penalty = Severity.MAX, -30
    elif blocked_count == 1:
        severity, penalty = Severity.SERIOUS, -25
    elif brittle_count > 0:
        severity, penalty = Severity.MODERATE, -15
    else:
        severity, penalty = Severity.NONE, 0

    if blocked_count or brittle_count:
        blocked_paths = [p["path"] for p in blocked]
        brittle_paths = [p["path"] for p in brittle]
        if blocked_paths:
            print(f"  [ID 8] Blocked paths: {blocked_paths}")
        if brittle_paths:
            print(f"  [ID 8] Brittle paths: {brittle_paths}")

    return CheckResult(
        failure_id=8,
        criterion="Missing interdimensional FK",
        penalty=penalty,
        severity=severity,
        detail={"schemas": schema_detail},
    )
