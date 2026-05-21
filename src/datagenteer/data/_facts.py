"""Generate new sales fact rows for a target year/quarter, using natural dimension keys."""
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

_QUARTER_BOUNDS: dict[int, tuple[tuple[int, int], tuple[int, int]]] = {
    1: ((1, 1), (3, 31)),
    2: ((4, 1), (6, 30)),
    3: ((7, 1), (9, 30)),
    4: ((10, 1), (12, 31)),
}
_BASE_ANNUAL_FACTS = 1_000_000
_NOISE_RANGE = 0.15  # ±15% on per-quarter baseline


def _quarter_date_range(year: int, quarter: int) -> tuple[date, date]:
    (sm, sd), (em, ed) = _QUARTER_BOUNDS[quarter]
    return date(year, sm, sd), date(year, em, ed)


def _max_sales_id(source_dir: Path) -> int:
    """Read the last sales_id from the 2024 normalized fact file and return its integer."""
    for name in ("fact_sales_normalized_cleaned.csv", "fact_sales_normalized.csv"):
        fact_path = source_dir / name
        if fact_path.exists():
            break
    chunk = pd.read_csv(fact_path, usecols=["sales_id"]).tail(10)
    max_num = chunk["sales_id"].str.extract(r"SALES_(\d+)")[0].astype(int).max()
    return int(max_num)


def generate(
    source_dir: Path,
    output_path: Path,
    campaign_ids: list[str],
    year: int,
    quarter: int,
    fact_count: int | None,
    rng: np.random.Generator,
    salesperson_roster: dict[str, list[str]] | None = None,
) -> None:
    """Write a quarter's worth of sales fact rows using natural dimension keys.

    Output columns: sales_id, customer_id, product_id, store_id, salesperson_id,
                    campaign_id, sales_date, total_amount
    (no _sk columns — surrogate key assignment is left to the warehouse pipeline)
    """
    q_start, q_end = _quarter_date_range(year, quarter)
    q_days = (q_end - q_start).days + 1

    if fact_count is None:
        base = round(_BASE_ANNUAL_FACTS * q_days / 365)
        n = max(1000, round(base * rng.uniform(1 - _NOISE_RANGE, 1 + _NOISE_RANGE)))
    else:
        n = fact_count

    # Load natural keys from 2024 dimension CSVs
    customer_ids = pd.read_csv(source_dir / "dim_customers.csv", usecols=["customer_id"])["customer_id"].tolist()
    product_ids  = pd.read_csv(source_dir / "dim_products.csv",  usecols=["product_id"])["product_id"].tolist()
    store_ids    = pd.read_csv(source_dir / "dim_stores.csv",    usecols=["store_id"])["store_id"].tolist()

    sp_csv = "dim_salespersons_cleaned.csv" if (source_dir / "dim_salespersons_cleaned.csv").exists() else "dim_salespersons.csv"
    sp_ids = pd.read_csv(source_dir / sp_csv, usecols=["salesperson_id"])["salesperson_id"].tolist()

    start_int = _max_sales_id(source_dir) + 1

    # Sales IDs: SALES_XXXXXXX (zero-padded 7 digits)
    sales_ids = [f"SALES_{i:07d}" for i in range(start_int, start_int + n)]

    # Dates: uniform datetimes within the quarter
    day_offsets = rng.integers(0, q_days, size=n)
    hours   = rng.integers(0, 24, size=n)
    minutes = rng.integers(0, 60, size=n)
    seconds = rng.integers(0, 60, size=n)
    sales_dates = [
        f"{q_start + timedelta(days=int(d))}T{h:02d}:{m:02d}:{s:02d}"
        for d, h, m, s in zip(day_offsets, hours, minutes, seconds)
    ]

    # Amounts: log-normal (median ~1500, σ=0.7) — right-skewed, realistic retail distribution
    amounts = rng.lognormal(mean=np.log(1500), sigma=0.7, size=n)
    amounts = np.clip(amounts, 10.0, 9999.99).round(2)

    # FK sampling — uniform across all natural keys
    # Customer: mild Pareto tilt (top 5% customers get 4× weight)
    n_top = max(1, len(customer_ids) // 20)
    cust_weights = np.ones(len(customer_ids))
    cust_weights[:n_top] = 4.0
    cust_weights /= cust_weights.sum()
    sampled_customers = [customer_ids[i] for i in rng.choice(len(customer_ids), size=n, p=cust_weights)]

    sampled_products  = [product_ids[i]  for i in rng.integers(0, len(product_ids),  size=n)]
    sampled_stores    = [store_ids[i]    for i in rng.integers(0, len(store_ids),    size=n)]
    sampled_campaigns = [campaign_ids[i] for i in rng.integers(0, len(campaign_ids), size=n)]

    if salesperson_roster is not None:
        store_arr = np.array(sampled_stores)
        sp_arr = np.empty(n, dtype=object)
        for sid in set(sampled_stores):
            mask = store_arr == sid
            roster = salesperson_roster[sid]
            sp_arr[mask] = [roster[i] for i in rng.integers(0, len(roster), size=int(mask.sum()))]
        sampled_salespersons = sp_arr.tolist()
    else:
        sampled_salespersons = [sp_ids[i] for i in rng.integers(0, len(sp_ids), size=n)]

    df = pd.DataFrame({
        "sales_id":        sales_ids,
        "customer_id":     sampled_customers,
        "product_id":      sampled_products,
        "store_id":        sampled_stores,
        "salesperson_id":  sampled_salespersons,
        "campaign_id":     sampled_campaigns,
        "sales_date":      sales_dates,
        "total_amount":    amounts,
    })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False)
    print(f"  sales: {n:,} rows written ({sales_ids[0]} → {sales_ids[-1]})")
