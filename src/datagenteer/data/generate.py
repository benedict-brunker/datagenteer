"""CLI entry point for synthetic 2025 data generation.

Usage:
    poetry run python -m datagenteer.data.generate \\
        --source-dir data/2024 \\
        --output-dir data/2025 \\
        --sql-dir postgres_setup/sql_scripts/v2 \\
        --year 2025 --quarter 1 \\
        --change-fraction 0.10 \\
        --seed 6

        To reproduce results, use --seed 6, or pass nothing to --seed to default to 6
"""
import argparse
from pathlib import Path

import numpy as np

from datagenteer.data import _customers, _campaigns, _facts, _sql_writer
from datagenteer.data._salesperson_store import build_roster_from_csv

def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Generate synthetic 2025 retail data sources.")
    p.add_argument("--source-dir",       required=True, type=Path, help="Path to 2024 CSV directory")
    p.add_argument("--output-dir",       required=True, type=Path, help="Output directory for 2025 CSVs")
    p.add_argument("--sql-dir",          required=True, type=Path, help="Output directory for SQL loading scripts")
    p.add_argument("--attributes-dir",   type=Path, default=None,  help="Path to attributes/ directory (default: <source-dir>/../attributes)")
    p.add_argument("--year",             type=int,   default=2025)
    p.add_argument("--quarter",          type=int,   default=1, choices=[1, 2, 3, 4])
    p.add_argument("--change-fraction",  type=float, default=0.10, help="Fraction of customers with changed attributes")
    p.add_argument("--seed",             type=int,   default=6)
    p.add_argument("--fact-count",       type=int,   default=None, help="Override fact row count (default: auto-scaled to quarter)")
    return p.parse_args()


def main() -> None:
    args = _parse_args()
    rng = np.random.default_rng(args.seed)

    attributes_dir = args.attributes_dir or (args.source_dir.parent / "attributes")
    if not attributes_dir.exists():
        raise FileNotFoundError(f"Attributes directory not found: {attributes_dir}")

    print(f"Generating {args.year} Q{args.quarter} data (seed={args.seed}, change_fraction={args.change_fraction:.0%})")

    print("Customers...")
    _customers.generate(
        source_dir=args.source_dir,
        attributes_dir=attributes_dir,
        output_path=args.output_dir / "customers.csv",
        change_fraction=args.change_fraction,
        rng=rng,
    )

    print("Campaigns...")
    campaign_ids = _campaigns.generate(
        source_dir=args.source_dir,
        output_path=args.output_dir / "campaigns.csv",
        year=args.year,
        quarter=args.quarter,
        rng=rng,
    )

    print("Sales facts...")
    sp_cleaned = args.source_dir / "dim_salespersons_cleaned.csv"
    salesperson_roster = (
        build_roster_from_csv(sp_cleaned, args.source_dir / "dim_stores.csv")
        if sp_cleaned.exists() else None
    )
    _facts.generate(
        source_dir=args.source_dir,
        output_path=args.output_dir / "sales.csv",
        campaign_ids=campaign_ids,
        year=args.year,
        quarter=args.quarter,
        fact_count=args.fact_count,
        rng=rng,
        salesperson_roster=salesperson_roster,
    )

    print("SQL scripts...")
    _sql_writer.write(sql_dir=args.sql_dir)

    print("Done.")


if __name__ == "__main__":
    main()
