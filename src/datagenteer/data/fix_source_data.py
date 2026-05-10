"""One-time script: fix salesperson-store consistency in 2024 source data.

Adds store_sk to dim_salespersons, expands the salesperson pool to --target-count,
and resamples salesperson_sk in fact_sales_normalized conditioned on store_sk.

Original files are moved to <source-dir>/.archive/. Cleaned outputs are written
with the _cleaned suffix so they coexist safely with the originals during review.

Usage:
    poetry run python -m datagenteer.data.fix_source_data \\
        --source-dir data/2024 \\
        --target-count 2500 \\
        --seed 6
"""
import argparse
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from datagenteer.data._salesperson_store import build_assignment


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Fix salesperson-store integrity in 2024 source CSVs.")
    p.add_argument("--source-dir",     required=True, type=Path, help="Path to 2024 CSV directory")
    p.add_argument("--attributes-dir", type=Path,    default=None)
    p.add_argument("--target-count",   type=int,     default=2500, help="Target salesperson pool size")
    p.add_argument("--seed",           type=int,     default=6)
    return p.parse_args()


def _archive(path: Path, archive_dir: Path) -> None:
    archive_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), archive_dir / path.name)
    print(f"  archived: {path.name}")


def main() -> None:
    args = _parse_args()
    rng = np.random.default_rng(args.seed)
    source_dir: Path = args.source_dir
    attributes_dir: Path = args.attributes_dir or (source_dir.parent / "attributes")
    archive_dir = source_dir / ".archive"

    print(f"seed={args.seed}  target_count={args.target_count}")

    dim_sp = pd.read_csv(source_dir / "dim_salespersons.csv")
    dim_stores = pd.read_csv(source_dir / "dim_stores.csv")

    print("Building store-salesperson assignment...")
    updated_sp, roster = build_assignment(
        dim_salespersons=dim_sp,
        dim_stores=dim_stores,
        attributes_dir=attributes_dir,
        target_count=args.target_count,
        rng=rng,
    )

    headcounts = pd.Series([len(v) for v in roster.values()])
    role_counts = updated_sp["salesperson_role"].value_counts().to_dict()
    print(f"  salespersons: {len(updated_sp)}")
    print(f"  headcount per store: min={headcounts.min()}  max={headcounts.max()}  "
          f"mean={headcounts.mean():.1f}  std={headcounts.std():.2f}")
    print(f"  roles: {role_counts}")

    # Write dim_salespersons_cleaned.csv
    _archive(source_dir / "dim_salespersons.csv", archive_dir)
    out_sp = source_dir / "dim_salespersons_cleaned.csv"
    updated_sp.to_csv(out_sp, index=False)
    print(f"  written: {out_sp.name}")

    # Fix fact_sales_normalized.csv
    print("Resampling salesperson_sk in fact_sales_normalized.csv...")
    facts_path = source_dir / "fact_sales_normalized.csv"
    facts = pd.read_csv(facts_path)

    new_sp_vals = np.empty(len(facts), dtype=np.int64)
    for store_sk, sp_sks in roster.items():
        mask = (facts["store_sk"] == store_sk).values
        new_sp_vals[mask] = rng.choice(sp_sks, size=int(mask.sum()))
    facts["salesperson_sk"] = new_sp_vals

    _archive(facts_path, archive_dir)
    out_facts = source_dir / "fact_sales_normalized_cleaned.csv"
    facts.to_csv(out_facts, index=False)
    print(f"  written: {out_facts.name} ({len(facts):,} rows)")

    # Verify: every salesperson_sk should map to the same store_sk as the row
    sp_store_map = updated_sp.set_index("salesperson_sk")["store_sk"]
    mismatches = int((facts["salesperson_sk"].map(sp_store_map) != facts["store_sk"]).sum())
    status = "OK" if mismatches == 0 else f"FAIL ({mismatches} mismatches)"
    print(f"  consistency check: {status}")

    print("Done.")


if __name__ == "__main__":
    main()
