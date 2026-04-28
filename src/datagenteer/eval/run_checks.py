"""
Evaluation runner — execute all implemented checks for a single experiment run.

Usage (from the repo root, with src/ on PYTHONPATH):

    PYTHONPATH=src python -m datagenteer.eval.run_checks

Or with an explicit .env path:

    PYTHONPATH=src python -m datagenteer.eval.run_checks --env /path/to/.env

To restrict the duplicate check to one pipeline:

    PYTHONPATH=src python -m datagenteer.eval.run_checks --pipeline d_gold
"""

from __future__ import annotations
import argparse
import json

from .config import load_config
from .db import get_connection
from .checks import id31_ingestion, id02_duplicates


def main(env_path: str = ".env", pipeline: str | None = None) -> None:
    config = load_config(env_path)
    pipelines = [pipeline] if pipeline else None

    with get_connection(config) as conn:
        results = [
            id31_ingestion.run(config, conn),
            id02_duplicates.run(config, conn, pipelines=pipelines),
        ]

    total_penalty = sum(r.penalty for r in results)

    print("\n=== Evaluation Results ===")
    for r in results:
        print(r)
    print(f"\nTotal penalty: {total_penalty}")
    print("\n=== Detail ===")
    for r in results:
        print(f"\n--- ID {r.failure_id}: {r.criterion} ---")
        print(json.dumps(r.detail, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", default=".env", help="Path to .env file")
    parser.add_argument(
        "--pipeline",
        choices=["d_gold", "n_gold"],
        default=None,
        help="Restrict duplicate check to one pipeline (default: both)",
    )
    args = parser.parse_args()
    main(env_path=args.env, pipeline=args.pipeline)
