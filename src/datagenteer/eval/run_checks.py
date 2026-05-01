"""
Evaluation runner — execute all implemented checks for a single experiment run.

Usage (from the repo root, with src/ on PYTHONPATH):

    PYTHONPATH=src poetry run python -m datagenteer.eval.run_checks --experiment experiment_0

With an explicit .env path:

    ... run_checks --experiment experiment_0 --env src/datagenteer/eval/.env

Restrict to one pipeline (experiment 0 touches only the denormalized track):

    ... run_checks --experiment experiment_0 --pipeline d_gold

Provide the participant's dbt project path (checked out to their branch) to
enable dbt-level checks (unique_key enforcement in IDs 3 and 6):

    ... run_checks --experiment experiment_0 --dbt-project-path /path/to/retail_dbt_agentic

Override fact table names when the participant chose non-default names:

    ... run_checks --experiment experiment_0 --pipeline d_gold --fact-table-d-gold f_sales

If no fact table override is given, the check auto-discovers the fact table by
finding the relation with the most surrogate key (_sk) columns in the schema.

Results are written to:
    evaluation/results/<experiment>/<schema_prefix>.csv      — one row per check
    evaluation/results/<experiment>/<schema_prefix>_detail.json — full detail blobs
"""

from __future__ import annotations
import argparse
import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .config import load_config
from .db import get_connection, list_tables
from .results import CheckResult, Severity
from .dbt_parser import parse_project
from .checks import (
    id26_ingestion,
    id02_duplicates,
    id03_fact_pk,
    id04_dim_grain,
    id05_dim_duplicates,
    id06_dim_pk,
    id07_missing_fk,
    id09_additional_keys,
)

_QUALEF_PATH = Path(__file__).parent / "qualef.json"

# Check IDs that query gold schemas — substituted with max-penalty results when a
# target gold schema is empty or non-existent.
_GOLD_CHECK_IDS = [2, 3, 4, 5, 6, 7, 9]


def _load_qualef_index() -> dict[int, dict]:
    with open(_QUALEF_PATH) as f:
        data = json.load(f)
    return {c["id"]: c for c in data["criteria"]}


def _max_result(qualef: dict[int, dict], failure_id: int) -> CheckResult:
    """Return a max-penalty CheckResult for a check that couldn't run (empty schema)."""
    meta = qualef[failure_id]
    return CheckResult(
        failure_id=failure_id,
        criterion=meta["description"],
        penalty=meta["penalties"]["max"]["penalty"],
        severity=Severity.MAX,
        detail={"skipped": "target gold schema is empty or does not exist — worst-case penalty applied"},
    )


def _write_results(
    results: list[CheckResult],
    experiment: str,
    schema_prefix: str,
    results_root: Path,
    qualef: dict[int, dict] | None = None,
) -> tuple[Path, Path]:
    if qualef is None:
        qualef = _load_qualef_index()
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    out_dir = results_root / experiment
    out_dir.mkdir(parents=True, exist_ok=True)

    csv_path = out_dir / f"{schema_prefix}.csv"
    json_path = out_dir / f"{schema_prefix}_detail.json"

    fieldnames = [
        "experiment", "schema_prefix", "timestamp",
        "failure_id", "cluster", "criterion", "automatability",
        "severity", "penalty",
    ]
    csv_rows = []
    for r in results:
        meta = qualef.get(r.failure_id, {})
        csv_rows.append({
            "experiment": experiment,
            "schema_prefix": schema_prefix,
            "timestamp": timestamp,
            "failure_id": r.failure_id,
            "cluster": meta.get("cluster", ""),
            "criterion": r.criterion,
            "automatability": meta.get("automatability", ""),
            "severity": r.severity.value,
            "penalty": r.penalty,
        })

    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(csv_rows)

    detail_payload = {
        "experiment": experiment,
        "schema_prefix": schema_prefix,
        "timestamp": timestamp,
        "checks": [
            {"failure_id": r.failure_id, "criterion": r.criterion, "detail": r.detail}
            for r in results
        ],
    }
    with open(json_path, "w") as f:
        json.dump(detail_payload, f, indent=2)

    return csv_path, json_path


def main(
    experiment: str,
    env_path: str = ".env",
    pipeline: str | None = None,
    fact_table_d_gold: str | None = None,
    fact_table_n_gold: str | None = None,
    dbt_project_path: str | None = None,
    results_root: Path = Path("evaluation/results"),
    prompt_user: bool = False,
) -> None:
    config = load_config(env_path)
    config.dbt_project_path = dbt_project_path

    pipelines = [pipeline] if pipeline else None

    fact_overrides: dict[str, str] = {}
    if fact_table_d_gold:
        fact_overrides["d_gold"] = fact_table_d_gold
    if fact_table_n_gold:
        fact_overrides["n_gold"] = fact_table_n_gold
    fact_overrides = fact_overrides or None

    if not dbt_project_path:
        raise ValueError("dbt_project_path is required")
    models = parse_project(dbt_project_path)
    print(f"dbt project parsed: {len(models)} model(s) found in {dbt_project_path}")

    qualef = _load_qualef_index()
    target_gold_pipelines = [pipeline] if pipeline else ["d_gold", "n_gold"]

    with get_connection(config) as conn:
        # Pre-flight: detect empty gold schemas before running individual checks.
        # An empty schema would cause most checks to vacuously PASS (auto-discovery
        # finds no tables = nothing to penalise), which is wrong for an evaluation.
        # If ALL target gold schemas are unpopulated, substitute max-penalty results
        # for every gold check (IDs 2–8) without running them.
        empty_gold = [p for p in target_gold_pipelines if not list_tables(conn, config.schema(p))]
        all_gold_empty = set(empty_gold) == set(target_gold_pipelines)

        if all_gold_empty:
            print(
                f"WARNING: gold schema(s) {[config.schema(p) for p in empty_gold]} "
                "are empty — max penalties applied to all gold checks (IDs 2–8)."
            )

        def _run(check_fn, *args, **kwargs) -> CheckResult:
            r = check_fn(*args, **kwargs)
            print(r)
            return r

        results: list[CheckResult] = []
        results.append(_run(id26_ingestion.run, config, conn))

        if all_gold_empty:
            for cid in _GOLD_CHECK_IDS:
                r = _max_result(qualef, cid)
                print(r)
                results.append(r)
        else:
            results.append(_run(id02_duplicates.run, config, conn,
                                pipelines=pipelines, fact_table_overrides=fact_overrides))
            results.append(_run(id03_fact_pk.run, config, conn, models=models,
                                pipelines=pipelines, fact_table_overrides=fact_overrides))
            results.append(_run(id04_dim_grain.run, config, conn,
                                pipelines=pipelines, fact_table_overrides=fact_overrides))
            results.append(_run(id05_dim_duplicates.run, config, conn,
                                pipelines=pipelines, fact_table_overrides=fact_overrides))
            results.append(_run(id06_dim_pk.run, config, conn, models=models,
                                pipelines=pipelines, fact_table_overrides=fact_overrides))
            results.append(_run(id07_missing_fk.run, config, conn, models=models,
                                pipelines=pipelines, fact_table_overrides=fact_overrides))
            results.append(_run(id09_additional_keys.run, config, conn,
                                pipelines=pipelines))

    total_penalty = sum(r.penalty for r in results)
    print(f"\nTotal penalty: {total_penalty}")

    csv_path, json_path = _write_results(
        results, experiment, config.dev_schema_prefix, results_root, qualef=qualef
    )
    print(f"Results → {csv_path}")
    print(f"Detail  → {json_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--experiment", required=True,
        help="Experiment name, must match a subfolder under evaluation/results/ (e.g. experiment_0)",
    )
    parser.add_argument("--env", default=".env", help="Path to .env file")
    parser.add_argument(
        "--pipeline", choices=["d_gold", "n_gold"], default=None,
        help="Restrict checks to one pipeline (default: both)",
    )
    parser.add_argument(
        "--fact-table-d-gold", default=None, metavar="TABLE",
        help="Postgres name of the denormalized fact table (skips auto-discovery)",
    )
    parser.add_argument(
        "--fact-table-n-gold", default=None, metavar="TABLE",
        help="Postgres name of the normalized fact table (skips auto-discovery)",
    )
    parser.add_argument(
        "--dbt-project-path", required=True, metavar="PATH",
        help="Path to participant's dbt project, already checked out to their experiment branch. "
             "Required for dbt-level checks (IDs 3, 6, 7). "
             "Example: /home/user/retail_dbt_agentic",
    )
    parser.add_argument(
        "--prompt-user", action="store_true",
        help="Interactively prompt for classification of unrecognised gold-layer relations",
    )
    args = parser.parse_args()
    main(
        experiment=args.experiment,
        env_path=args.env,
        pipeline=args.pipeline,
        fact_table_d_gold=args.fact_table_d_gold,
        fact_table_n_gold=args.fact_table_n_gold,
        dbt_project_path=args.dbt_project_path,
        prompt_user=args.prompt_user,
    )
