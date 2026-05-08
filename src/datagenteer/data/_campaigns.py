"""Generate new campaigns for a target year/quarter."""
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

_ADJECTIVES = [
    "Mega", "Super", "Flash", "Power", "Spring", "Winter", "Smart", "Best",
    "Ultimate", "Grand", "Fresh", "Bold", "Prime", "Peak", "Golden", "New Year",
    "Summer", "Autumn", "Weekend", "Holiday",
]
_THEMES = [
    "Sale", "Savings", "Deals", "Blitz", "Bonanza", "Event",
    "Clearance", "Extravaganza", "Rush", "Fiesta", "Showcase",
    "Marathon", "Sweep", "Bargain Hunt", "Value Days",
]
_QUARTER_BOUNDS: dict[int, tuple[tuple[int, int], tuple[int, int]]] = {
    1: ((1, 1), (3, 31)),
    2: ((4, 1), (6, 30)),
    3: ((7, 1), (9, 30)),
    4: ((10, 1), (12, 31)),
}


def _quarter_date_range(year: int, quarter: int) -> tuple[date, date]:
    (sm, sd), (em, ed) = _QUARTER_BOUNDS[quarter]
    return date(year, sm, sd), date(year, em, ed)


def _random_date(q_start: date, q_end: date, rng: np.random.Generator) -> date:
    span = (q_end - q_start).days
    return q_start + timedelta(days=int(rng.integers(0, span + 1)))


def _next_campaign_id(source_dir: Path) -> int:
    """Return the integer after the current max campaign_id (e.g. 50 → 51)."""
    df = pd.read_csv(source_dir / "dim_campaigns.csv", usecols=["campaign_id"])
    max_num = df["campaign_id"].str.extract(r"CAMP_(\d+)")[0].astype(int).max()
    return int(max_num) + 1


def generate(
    source_dir: Path,
    output_path: Path,
    year: int,
    quarter: int,
    rng: np.random.Generator,
) -> list[str]:
    """Write new campaigns for the target quarter; return the list of new campaign_ids."""
    q_start, q_end = _quarter_date_range(year, quarter)

    # Scale 2024 count (50 campaigns / year) to quarter length with ±20% noise
    q_days = (q_end - q_start).days + 1
    base = round(50 * q_days / 365)
    n_campaigns = max(5, round(base * rng.uniform(0.8, 1.2)))

    first_id = _next_campaign_id(source_dir)

    # Generate unique names using adjective + theme combinations
    name_pool = [f"{adj} {theme}" for adj in _ADJECTIVES for theme in _THEMES]
    rng.shuffle(name_pool)
    names = name_pool[:n_campaigns]

    campaign_ids = [f"CAMP_{first_id + i:03d}" for i in range(n_campaigns)]

    start_dates = [_random_date(q_start, q_end - timedelta(days=14), rng) for _ in range(n_campaigns)]

    end_dates: list[str] = []
    for sd in start_dates:
        if rng.random() < 0.70:
            duration = int(rng.integers(14, 61))
            end_dates.append(str(sd + timedelta(days=duration)))
        else:
            end_dates.append("")  # campaign still active at export time

    # Log-normal budget distribution centred on median of 2024 (~600K), σ=0.3
    budgets = rng.lognormal(mean=np.log(600_000), sigma=0.3, size=n_campaigns)
    budgets = np.round(budgets).astype(int)

    df = pd.DataFrame({
        "campaign_id": campaign_ids,
        "campaign_name": names,
        "start_date": [str(d) for d in start_dates],
        "end_date": end_dates,
        "campaign_budget": budgets,
    })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False)
    print(f"  campaigns: {n_campaigns} rows written (ids {campaign_ids[0]}–{campaign_ids[-1]})")
    return campaign_ids
