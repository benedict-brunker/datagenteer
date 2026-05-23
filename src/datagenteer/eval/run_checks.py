"""
Evaluation runner — execute all implemented checks for a single experiment run.

Usage (from the repo root, with the poetry package installed):

    poetry run python -m datagenteer.eval.run_checks --experiment experiment_0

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
    evaluation/results/<experiment>/<schema_prefix>/<schema_prefix>.csv          — one row per check
    evaluation/results/<experiment>/<schema_prefix>/<schema_prefix>_detail.json  — full detail blobs
    evaluation/results/<experiment>/<schema_prefix>/<schema_prefix>_summary.md   — human-readable summary
"""

from __future__ import annotations
import argparse
import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .core.config import load_config
from .core.db import get_connection, list_tables
from .core.results import CheckResult, Severity
from .warehouse.dbt_parser import parse_project
from .reporting import markdown_report
from .warehouse import latency
from .checks import (
    id01_fact_grain,
    id02_duplicates,
    id03_fact_pk,
    id04_dim_grain,
    id05_dim_duplicates,
    id06_dim_pk,
    id07_missing_fk,
    id08_interdim_fk,
    id09_additional_keys,
    id30_naming,
    id31_ingestion,
    id32_warehouse_org,
)

_QUALEF_PATH = Path(__file__).parent / "qualef.json"

# Check IDs that query gold schemas — substituted with max-penalty results when a
# target gold schema is empty or non-existent.
_GOLD_CHECK_IDS = [2, 3, 4, 5, 6, 7, 8, 9]

# Maps the final component of a known dbt project path to the required schema prefix.
# Guards against accidentally scoring the wrong participant's schemas.
_REPO_PREFIX_RULES: dict[str, str] = {
    "retail_dbt_agentic": "agt",
    "retail_dbt_robotic":  "dbt",
}

# Default gold pipeline suffixes per experiment.
# Experiment 0 uses separate n_gold/d_gold pipelines; Experiment 1+ uses a
# single unified gold schema (no n_/d_ prefix).
_EXPERIMENT_GOLD_PIPELINES: dict[str, list[str]] = {
    "experiment_0": ["d_gold", "n_gold"],
    "experiment_1": ["gold"],
}


def _validate_schema_prefix(dbt_project_path: str, schema_prefix: str) -> None:
    repo_name = Path(dbt_project_path).name
    required_prefix = _REPO_PREFIX_RULES.get(repo_name)
    if required_prefix and not schema_prefix.startswith(required_prefix):
        raise ValueError(
            f"Schema prefix '{schema_prefix}' does not match the expected prefix "
            f"'{required_prefix}*' for dbt project '{repo_name}'. "
            f"You may be about to overwrite the wrong participant's results — aborting."
        )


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
    latency_records: list[dict] | None = None,
) -> tuple[Path, Path, Path, Path | None]:
    if qualef is None:
        qualef = _load_qualef_index()
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    out_dir = results_root / experiment / schema_prefix
    out_dir.mkdir(parents=True, exist_ok=True)

    csv_path = out_dir / f"{schema_prefix}.csv"
    json_path = out_dir / f"{schema_prefix}_detail.json"
    md_path = out_dir / f"{schema_prefix}_summary.md"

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
    if latency_records is not None:
        detail_payload["latency"] = latency_records

    with open(json_path, "w") as f:
        json.dump(detail_payload, f, indent=2)

    md_content = markdown_report.generate(
        results, experiment, schema_prefix, timestamp, qualef,
        latency_records=latency_records,
    )
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_content)

    lat_path: Path | None = None
    if latency_records:
        lat_path = out_dir / f"{schema_prefix}_latency.csv"
        lat_fields = [
            "experiment", "schema_prefix", "timestamp",
            "pipeline", "schema", "view",
            "planning_ms", "execution_ms", "top_node", "error",
        ]
        with open(lat_path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=lat_fields, extrasaction="ignore")
            writer.writeheader()
            for rec in latency_records:
                writer.writerow({
                    "experiment": experiment,
                    "schema_prefix": schema_prefix,
                    "timestamp": timestamp,
                    **rec,
                })

    return csv_path, json_path, md_path, lat_path


def main(
    experiment: str,
    schema_prefix: str,
    env_path: str = ".env",
    pipeline: str | None = None,
    fact_table_d_gold: str | None = None,
    fact_table_n_gold: str | None = None,
    fact_table_gold: str | None = None,
    dbt_project_path: str | None = None,
    results_root: Path = Path("evaluation/results"),
    prompt_user: bool = False,
) -> None:
    config = load_config(env_path)
    config.dev_schema_prefix = schema_prefix
    config.dbt_project_path = dbt_project_path

    default_gold_pipelines = _EXPERIMENT_GOLD_PIPELINES.get(experiment, ["d_gold", "n_gold"])
    target_gold_pipelines = [pipeline] if pipeline else default_gold_pipelines

    fact_overrides: dict[str, str] = {}
    if fact_table_d_gold:
        fact_overrides["d_gold"] = fact_table_d_gold
    if fact_table_n_gold:
        fact_overrides["n_gold"] = fact_table_n_gold
    if fact_table_gold:
        fact_overrides["gold"] = fact_table_gold
    fact_overrides = fact_overrides or None

    if not dbt_project_path:
        raise ValueError("dbt_project_path is required")
    _validate_schema_prefix(dbt_project_path, schema_prefix)
    models = parse_project(dbt_project_path)
    print(f"dbt project parsed: {len(models)} model(s) found in {dbt_project_path}")

    # Cache mart view names for use by downstream steps (analyze.py) without
    # requiring a full dbt re-parse or DB query.
    mart_views_cache = sorted(
        info.postgres_name
        for info in models.values()
        if getattr(info, "sublayer", None) == "mart"
    )
    cache_dir = results_root / experiment / schema_prefix / "quant"
    cache_dir.mkdir(parents=True, exist_ok=True)
    with open(cache_dir / "mart_views.json", "w") as _f:
        json.dump({"mart_views": mart_views_cache}, _f, indent=2)
    print(f"Mart views cached: {mart_views_cache}")

    qualef = _load_qualef_index()

    # Per-experiment check configuration
    if experiment == "experiment_1":
        ingestion_map = id31_ingestion.EXP1_SOURCE_BRONZE_MAP
        interdim_paths = id08_interdim_fk.EXP1_INTERDIM_PATHS
        bronze_aliases = id09_additional_keys.EXP1_BRONZE_TABLE_ALIASES
    else:
        ingestion_map = None    # id31 uses SOURCE_BRONZE_MAP default
        interdim_paths = None   # id08 uses DEFAULT_INTERDIM_PATHS
        bronze_aliases = None   # id09 uses BRONZE_TABLE_ALIASES default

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
                "are empty — max penalties applied to all gold checks (IDs 2–9)."
            )

        def _run(check_fn, *args, **kwargs) -> CheckResult:
            t0 = time.perf_counter()
            r = check_fn(*args, **kwargs)
            print(f"  ↳ elapsed: {time.perf_counter() - t0:.2f}s")
            print(r)
            return r

        results: list[CheckResult] = []
        latency_records: list[dict] = []
        results.append(_run(id31_ingestion.run, config, conn,
                            source_bronze_map=ingestion_map))

        if all_gold_empty:
            for cid in _GOLD_CHECK_IDS:
                r = _max_result(qualef, cid)
                print(r)
                results.append(r)
        else:
            results.append(_run(id02_duplicates.run, config, conn,
                                pipelines=target_gold_pipelines, fact_table_overrides=fact_overrides))
            results.append(_run(id03_fact_pk.run, config, conn, models=models,
                                pipelines=target_gold_pipelines, fact_table_overrides=fact_overrides))
            results.append(_run(id04_dim_grain.run, config, conn, models=models,
                                pipelines=target_gold_pipelines, fact_table_overrides=fact_overrides))
            results.append(_run(id05_dim_duplicates.run, config, conn, models=models,
                                pipelines=target_gold_pipelines, fact_table_overrides=fact_overrides))
            results.append(_run(id06_dim_pk.run, config, conn, models=models,
                                pipelines=target_gold_pipelines, fact_table_overrides=fact_overrides))
            results.append(_run(id07_missing_fk.run, config, conn, models=models,
                                pipelines=target_gold_pipelines, fact_table_overrides=fact_overrides))
            results.append(_run(id08_interdim_fk.run, config, conn,
                                pipelines=target_gold_pipelines,
                                interdim_paths=interdim_paths,
                                fact_table_overrides=fact_overrides))
            results.append(_run(id09_additional_keys.run, config, conn,
                                pipelines=target_gold_pipelines,
                                bronze_aliases=bronze_aliases))
            results.append(_run(id32_warehouse_org.run, config, conn,
                                models=models, pipelines=target_gold_pipelines))

        # Signal checks always run regardless of gold schema state.
        results.append(_run(id01_fact_grain.run, config, conn, models=models,
                            pipelines=target_gold_pipelines, fact_table_overrides=fact_overrides))
        results.append(_run(id30_naming.run, config, conn,
                            models=models, pipelines=target_gold_pipelines))

        latency_records = latency.collect_latency(
            conn, models, config, target_gold_pipelines,
        )

    total_penalty = sum(r.penalty for r in results)
    print(f"\nTotal penalty: {total_penalty}  |  Score: {500 + total_penalty} / 500")

    csv_path, json_path, md_path, lat_path = _write_results(
        results, experiment, config.dev_schema_prefix, results_root,
        qualef=qualef, latency_records=latency_records,
    )
    print(f"Results → {csv_path}")
    print(f"Detail  → {json_path}")
    print(f"Summary → {md_path}")
    if lat_path:
        print(f"Latency → {lat_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--experiment", required=True,
        help="Experiment name, must match a subfolder under evaluation/results/ (e.g. experiment_0)",
    )
    parser.add_argument(
        "--schema-prefix", required=True, metavar="PREFIX",
        help="Participant's target.schema value from their dbt profiles.yml (e.g. agt_ws). "
             "Must start with 'agt' for retail_dbt_agentic or 'dbt' for retail_dbt_robotic.",
    )
    parser.add_argument("--env", default=".env", help="Path to .env file")
    parser.add_argument(
        "--pipeline", choices=["d_gold", "n_gold", "gold"], default=None,
        help="Restrict checks to one pipeline (default: experiment-appropriate default)",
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
        "--fact-table-gold", default=None, metavar="TABLE",
        help="Postgres name of the unified gold fact table — Experiment 1+ (skips auto-discovery)",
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
        schema_prefix=args.schema_prefix,
        env_path=args.env,
        pipeline=args.pipeline,
        fact_table_d_gold=args.fact_table_d_gold,
        fact_table_n_gold=args.fact_table_n_gold,
        fact_table_gold=args.fact_table_gold,
        dbt_project_path=args.dbt_project_path,
        prompt_user=args.prompt_user,
    )
