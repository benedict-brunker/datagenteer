"""Assign salespersons to home stores with realistic headcount distribution.

Each salesperson gets exactly one home store (store_sk). Store headcounts follow a
right-skewed lognormal distribution; every store is guaranteed 1 Manager (from the
existing store_manager_sk mapping) plus at least 1 of each non-manager role.
"""
from pathlib import Path

import numpy as np
import pandas as pd

_NON_MANAGER_ROLES = ["Salesperson", "Senior Salesperson", "Sales Associate"]
_FIRST_NAMES = [
    "James", "John", "Robert", "Michael", "William", "David", "Richard", "Joseph",
    "Thomas", "Charles", "Mary", "Patricia", "Jennifer", "Linda", "Barbara", "Elizabeth",
    "Susan", "Jessica", "Sarah", "Karen", "Lisa", "Nancy", "Betty", "Margaret",
    "Sandra", "Ashley", "Dorothy", "Kimberly", "Emily", "Donna", "Michelle", "Carol",
    "Amanda", "Melissa", "Deborah", "Stephanie", "Rebecca", "Sharon", "Laura", "Cynthia",
    "Christopher", "Daniel", "Paul", "Mark", "Donald", "George", "Kenneth", "Steven",
    "Edward", "Brian", "Ronald", "Anthony", "Kevin", "Jason", "Matthew", "Gary",
    "Timothy", "Jose", "Larry", "Jeffrey", "Frank", "Scott", "Eric", "Stephen",
]
_TOP_SURNAMES = 2000


def _load_surnames(attributes_dir: Path) -> tuple[list[str], np.ndarray]:
    df = pd.read_csv(attributes_dir / "surnames.csv", usecols=["name", "count"], nrows=_TOP_SURNAMES)
    names = df["name"].str.title().tolist()
    weights = df["count"].values.astype(float)
    weights /= weights.sum()
    return names, weights


def build_assignment(
    dim_salespersons: pd.DataFrame,
    dim_stores: pd.DataFrame,
    attributes_dir: Path,
    target_count: int,
    rng: np.random.Generator,
) -> tuple[pd.DataFrame, dict[int, list[int]]]:
    """Assign every salesperson a home store and expand the pool to target_count.

    Managers are pre-assigned via dim_stores.store_manager_sk. Non-managers are
    distributed with lognormal-weighted extras above the guaranteed baseline of 3
    per store (one of each non-manager role). Roles are reassigned to match slot order.

    Returns:
        updated_salespersons: DataFrame with store_sk column added and new rows appended
        roster: {store_sk (int): [salesperson_sk (int), ...]} including the manager
    """
    surnames, surname_weights = _load_surnames(attributes_dir)

    n_existing = len(dim_salespersons)
    n_new = target_count - n_existing
    if n_new < 0:
        raise ValueError(f"target_count {target_count} < existing {n_existing}")

    n_stores = len(dim_stores)
    store_sks = dim_stores["store_sk"].astype(int).tolist()

    # Pre-determined manager assignment from store_manager_sk
    store_to_manager = {
        int(row["store_sk"]): int(row["store_manager_sk"])
        for _, row in dim_stores.iterrows()
    }
    manager_sks = set(store_to_manager.values())

    # Non-manager quota per store: baseline 3 + lognormal extras
    n_nonmanagers = target_count - n_stores  # total non-manager slots
    n_baseline = n_stores * 3               # guaranteed minimum per store
    n_extra_total = n_nonmanagers - n_baseline

    lognormal_weights = rng.lognormal(mean=0.0, sigma=0.6, size=n_stores)
    raw_extras = lognormal_weights / lognormal_weights.sum() * n_extra_total
    extras = np.round(raw_extras).astype(int)
    # Fix rounding residual
    residual = int(n_extra_total - extras.sum())
    fracs = raw_extras - np.floor(raw_extras)
    if residual > 0:
        extras[np.argsort(-fracs)[:residual]] += 1
    elif residual < 0:
        extras[np.argsort(fracs)[:-residual]] -= 1

    quotas = {store_sks[i]: 3 + int(extras[i]) for i in range(n_stores)}

    # Generate new salesperson rows (roles assigned during distribution below)
    max_sk = int(dim_salespersons["salesperson_sk"].max())
    new_rows = []
    for j in range(n_new):
        sk = max_sk + j + 1
        first = _FIRST_NAMES[int(rng.integers(0, len(_FIRST_NAMES)))]
        last = surnames[rng.choice(len(surnames), p=surname_weights)]
        new_rows.append({
            "salesperson_sk": sk,
            "salesperson_id": f"SP{sk:05d}",
            "salesperson_name": f"{first} {last}",
        })

    # Shuffled pool of all non-manager sks (1500 existing + 500 new = 2000)
    existing_nm_sks = [
        int(sk) for sk in dim_salespersons["salesperson_sk"].tolist()
        if int(sk) not in manager_sks
    ]
    new_sks = [r["salesperson_sk"] for r in new_rows]
    nm_pool: list[int] = existing_nm_sks + new_sks
    rng.shuffle(nm_pool)

    # Distribute non-managers across stores; assign store_sk and role per slot
    store_sk_of: dict[int, int] = {}
    role_of: dict[int, str] = {}
    roster: dict[int, list[int]] = {}

    pool_iter = iter(nm_pool)
    for store_sk in store_sks:
        manager_sk = store_to_manager[store_sk]
        store_sk_of[manager_sk] = store_sk
        role_of[manager_sk] = "Manager"

        store_roster = [manager_sk]
        for slot in range(quotas[store_sk]):
            sp_sk = next(pool_iter)
            store_sk_of[sp_sk] = store_sk
            role_of[sp_sk] = _NON_MANAGER_ROLES[slot % len(_NON_MANAGER_ROLES)]
            store_roster.append(sp_sk)

        roster[store_sk] = store_roster

    # Reconstruct salespersons DataFrame with store_sk column and updated roles
    existing_records = dim_salespersons[
        ["salesperson_sk", "salesperson_id", "salesperson_name"]
    ].to_dict("records")
    all_records = existing_records + new_rows

    result_rows = [
        {
            "salesperson_sk": int(r["salesperson_sk"]),
            "salesperson_id": r["salesperson_id"],
            "salesperson_name": r["salesperson_name"],
            "salesperson_role": role_of[int(r["salesperson_sk"])],
            "store_sk": store_sk_of[int(r["salesperson_sk"])],
        }
        for r in all_records
    ]
    updated_salespersons = pd.DataFrame(result_rows)
    return updated_salespersons, roster


def build_roster_from_csv(
    salespersons_path: Path,
    stores_path: Path,
) -> dict[str, list[str]]:
    """Build {store_id: [salesperson_id, ...]} from the cleaned dimension CSVs."""
    sp_df = pd.read_csv(salespersons_path, usecols=["salesperson_id", "store_sk"])
    stores_df = pd.read_csv(stores_path, usecols=["store_sk", "store_id"])
    merged = sp_df.merge(stores_df, on="store_sk")
    return merged.groupby("store_id")["salesperson_id"].apply(list).to_dict()
