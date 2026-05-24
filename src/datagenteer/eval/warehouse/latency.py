"""
Measure query execution latency for gold mart views.

For each mart view in the gold schema, runs:
    EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT * FROM <schema>.<view>
twice and records the second measurement (warm cache).

Mart views are discovered from the parsed dbt project (sublayer == 'mart'),
then filtered to those that actually exist in the database.
"""

from __future__ import annotations
import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from psycopg2 import sql as psql
from psycopg2.extensions import QueryCanceledError

from ..core.config import load_config
from ..core.db import get_connection, list_tables
from .dbt_parser import parse_project

# Default gold pipeline suffixes per experiment — mirrors run_checks._EXPERIMENT_GOLD_PIPELINES.
_EXPERIMENT_GOLD_PIPELINES: dict[str, list[str]] = {
    "experiment_0": ["d_gold", "n_gold"],
    "experiment_1": ["gold"],
}

# Maps pipeline suffix → the 'pipeline' key used by dbt_parser.
# dbt_parser assigns 'd' for denormalized/, 'n' for normalized/ or no pipeline dir.
# 'gold' (exp1+ unified) has no pipeline dir, so dbt_parser assigns 'n'.
_SUFFIX_TO_PIPELINE_KEY: dict[str, str] = {
    "d_gold": "d",
    "n_gold": "n",
    "gold":   "n",
}


def _mart_postgres_names(models: dict, pipeline: str) -> frozenset[str]:
    return frozenset(
        postgres_name
        for (pip, lyr, postgres_name), info in models.items()
        if pip == pipeline and lyr == "gold" and getattr(info, "sublayer", None) == "mart"
    )


def _explain_analyze(conn, schema: str, view: str) -> dict:
    """Execute EXPLAIN ANALYZE and return {planning_ms, execution_ms, top_node}."""
    q = psql.SQL(
        "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT * FROM {}.{}"
    ).format(psql.Identifier(schema), psql.Identifier(view))
    with conn.cursor() as cur:
        cur.execute(q)
        raw = cur.fetchone()[0]

    plan = raw if not isinstance(raw, str) else json.loads(raw)
    entry = plan[0] if isinstance(plan, list) else plan
    return {
        "planning_ms": entry.get("Planning Time"),
        "execution_ms": entry.get("Execution Time"),
        "top_node": entry.get("Plan", {}).get("Node Type"),
    }


def measure_mart_latency(
    conn, schema: str, mart_views: list[str], timeout_ms: int = 30_000
) -> list[dict]:
    """
    Time each mart view. Runs twice; returns second measurement (warm cache).

    A per-query statement_timeout of ``timeout_ms`` is set. If a query exceeds
    it, ``execution_ms`` is recorded as 0 (view exists but is too slow to score).

    Returns one record per view:
        {schema, view, planning_ms, execution_ms, top_node, error}
    """
    records = []
    for view in mart_views:
        record: dict = {
            "schema": schema,
            "view": view,
            "planning_ms": None,
            "execution_ms": None,
            "top_node": None,
            "error": None,
        }
        try:
            with conn.cursor() as cur:
                cur.execute(f"SET LOCAL statement_timeout = {timeout_ms}")
            for _ in range(2):
                timing = _explain_analyze(conn, schema, view)
            record.update(timing)
            print(
                f"  [latency] {schema}.{view}: "
                f"plan={record['planning_ms']:.1f}ms "
                f"exec={record['execution_ms']:.1f}ms "
                f"top_node={record['top_node']}"
            )
        except QueryCanceledError:
            conn.rollback()
            record["execution_ms"] = 0
            record["error"] = f"timeout (>{timeout_ms}ms)"
            print(f"  [latency] {schema}.{view}: TIMEOUT (>{timeout_ms}ms) — scored 0")
        except Exception as exc:
            conn.rollback()
            record["error"] = str(exc)
            print(f"  [latency] {schema}.{view}: ERROR — {exc}")
        records.append(record)
    return records


def collect_latency(
    conn,
    models: dict,
    config,
    pipelines: list[str],
    timeout_ms: int = 30_000,
) -> list[dict]:
    """
    Discover mart views for each pipeline and measure their latency.

    Cross-references dbt mart model definitions against tables that actually
    exist in the database.

    Absent views (not yet materialised) are recorded with execution_ms = -1.
    Views that exceed timeout_ms are recorded with execution_ms = 0.

    Records include a 'pipeline' key for cross-participant CSV aggregation.
    """
    all_records: list[dict] = []

    for suffix in pipelines:
        pipeline_char = _SUFFIX_TO_PIPELINE_KEY.get(suffix, suffix[0])
        schema = config.schema(suffix)
        mart_names = sorted(_mart_postgres_names(models, pipeline_char))

        if not mart_names:
            print(f"\n[latency] No mart models found for pipeline {suffix} — skipping.")
            continue

        existing = set(list_tables(conn, schema))
        present = [v for v in mart_names if v in existing]
        absent  = [v for v in mart_names if v not in existing]

        if absent:
            print(f"\n[latency] {schema}: mart view(s) not in DB — recording as absent: {absent}")
            for view in absent:
                all_records.append({
                    "pipeline": suffix,
                    "schema": schema,
                    "view": view,
                    "planning_ms": None,
                    "execution_ms": -1,
                    "top_node": None,
                    "error": "view not in database",
                })

        if present:
            print(f"\n[latency] Measuring mart view latency in {schema}")
            records = measure_mart_latency(conn, schema, present, timeout_ms=timeout_ms)
            for r in records:
                r["pipeline"] = suffix
            all_records.extend(records)

    return all_records


# ---------------------------------------------------------------------------
# Standalone entry point
# ---------------------------------------------------------------------------

def run(
    experiment: str,
    schema_prefix: str,
    dbt_project_path: str,
    env_path: str = ".env",
    pipeline: str | None = None,
    timeout_ms: int = 30_000,
    results_root: Path = Path("evaluation/results"),
) -> Path | None:
    """Measure mart view latency and write {schema_prefix}_latency.csv."""
    config = load_config(env_path)
    config.dev_schema_prefix = schema_prefix
    config.dbt_project_path = dbt_project_path

    default_pipelines = _EXPERIMENT_GOLD_PIPELINES.get(experiment, ["d_gold", "n_gold"])
    pipelines = [pipeline] if pipeline else default_pipelines

    models = parse_project(dbt_project_path)
    print(f"dbt project parsed: {len(models)} model(s) found in {dbt_project_path}")

    with get_connection(config) as conn:
        records = collect_latency(conn, models, config, pipelines, timeout_ms=timeout_ms)

    if not records:
        print("No latency records produced — no mart views found or all absent.")
        return None

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out_dir = results_root / experiment / schema_prefix / "quant"
    out_dir.mkdir(parents=True, exist_ok=True)
    lat_path = out_dir / f"{schema_prefix}_latency.csv"

    fields = [
        "experiment", "schema_prefix", "timestamp",
        "pipeline", "schema", "view",
        "planning_ms", "execution_ms", "top_node", "error",
    ]
    with open(lat_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for rec in records:
            writer.writerow({
                "experiment": experiment,
                "schema_prefix": schema_prefix,
                "timestamp": timestamp,
                **rec,
            })
    print(f"Latency → {lat_path}")
    return lat_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Measure mart view latency and write a latency CSV for one participant."
    )
    parser.add_argument("--experiment", required=True,
                        help="Experiment folder name, e.g. experiment_1")
    parser.add_argument("--schema-prefix", required=True, metavar="PREFIX",
                        help="Participant's target.schema value, e.g. agt_ws")
    parser.add_argument("--dbt-project-path", required=True, metavar="PATH",
                        help="Path to the participant's dbt project (checked out to their branch)")
    parser.add_argument("--env", default=".env", help="Path to .env file")
    parser.add_argument("--pipeline", choices=["d_gold", "n_gold", "gold"], default=None,
                        help="Restrict to one pipeline (default: experiment-appropriate)")
    parser.add_argument("--timeout-ms", type=int, default=30_000, metavar="MS",
                        help="Per-query statement timeout in milliseconds (default: 30000)")
    args = parser.parse_args()
    result = run(
        experiment=args.experiment,
        schema_prefix=args.schema_prefix,
        dbt_project_path=args.dbt_project_path,
        env_path=args.env,
        pipeline=args.pipeline,
        timeout_ms=args.timeout_ms,
    )
    sys.exit(0 if result else 1)
