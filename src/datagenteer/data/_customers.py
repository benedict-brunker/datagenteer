"""Generate a full CRM re-export of the customer dimension with controlled attribute drift."""
from pathlib import Path

import numpy as np
import pandas as pd

_PROVIDERS = ["gmail.com", "yahoo.com", "outlook.com"]
_TOP_SURNAMES = 2000  # sample from top-N most common surnames for realistic names


def _load_surnames(attributes_dir: Path) -> tuple[list[str], np.ndarray]:
    df = pd.read_csv(attributes_dir / "surnames.csv", usecols=["name", "count"], nrows=_TOP_SURNAMES)
    names = df["name"].str.title().tolist()
    weights = df["count"].values.astype(float)
    weights /= weights.sum()
    return names, weights


def generate(
    source_dir: Path,
    attributes_dir: Path,
    output_path: Path,
    change_fraction: float,
    rng: np.random.Generator,
) -> set[str]:
    """Write a full CRM customer re-export; return the set of changed customer_ids.

    Output columns: customer_id, first_name, last_name, email, residential_location
    (customer_sk and customer_segment are omitted — warehouse-generated artefacts).
    """
    df = pd.read_csv(
        source_dir / "dim_customers.csv",
        usecols=["customer_id", "first_name", "last_name", "email", "residential_location"],
    )

    cities = df["residential_location"].unique().tolist()
    surnames, surname_weights = _load_surnames(attributes_dir)

    n_change = max(1, round(len(df) * change_fraction))
    changed_pos = rng.choice(len(df), size=n_change, replace=False)

    result = df.copy()
    changed_ids: set[str] = set()

    for pos in changed_pos:
        original = df.iloc[pos]

        # Pick 1 or 2 independent change types (weighted toward single change)
        n_attrs = int(rng.choice([1, 2], p=[0.7, 0.3]))
        chosen = set(rng.choice(["location", "last_name", "email_provider"], size=n_attrs, replace=False).tolist())

        # Changing last_name implies email regeneration; skip separate email_provider change
        if "last_name" in chosen:
            chosen.discard("email_provider")
            new_last = surnames[rng.choice(len(surnames), p=surname_weights)]
            provider = rng.choice(_PROVIDERS)
            first = original["first_name"].lower()
            result.loc[pos, "last_name"] = new_last
            result.loc[pos, "email"] = f"{first}.{new_last.lower()}@{provider}"

        if "location" in chosen:
            other_cities = [c for c in cities if c != original["residential_location"]]
            result.loc[pos, "residential_location"] = rng.choice(other_cities)

        if "email_provider" in chosen:
            local, current_domain = original["email"].rsplit("@", 1)
            other = [p for p in _PROVIDERS if p != current_domain]
            result.loc[pos, "email"] = f"{local}@{rng.choice(other)}"

        changed_ids.add(original["customer_id"])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output_path, index=False)
    print(f"  customers: {len(result):,} rows written, {len(changed_ids):,} records changed")
    return changed_ids
