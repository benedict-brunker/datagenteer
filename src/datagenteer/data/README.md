# `datagenteer.data` — synthetic data generation

Generates the source data used in Experiment 2 (SCD tracking). Run all commands from the **repo root**.

---

## Entry points

### `generate` — produce 2025 quarterly source data

```bash
poetry run python -m datagenteer.data.generate \
  --source-dir data/2024 \
  --output-dir data/2025 \
  --sql-dir postgres_setup/sql_scripts/v2 \
  --year 2025 --quarter 1 \
  --change-fraction 0.10 \
  --seed 6
```

Reads 2024 dimensions as reference, writes three 2025 CSVs and three SQL loading scripts.

| Argument | Default | Description |
|---|---|---|
| `--source-dir` | required | Path to 2024 dimension CSVs |
| `--output-dir` | required | Where to write 2025 CSVs |
| `--sql-dir` | required | Where to write SQL loading scripts |
| `--year` | 2025 | Calendar year for fact dates |
| `--quarter` | 1 | Quarter (1–4) |
| `--change-fraction` | 0.10 | Fraction of customers with drifted attributes |
| `--seed` | 6 | RNG seed |
| `--fact-count` | auto | Override row count (default: ~250K ±15%) |
| `--attributes-dir` | `<source-dir>/../attributes` | Location of `surnames.csv` |

**Outputs:**

| File | Description |
|---|---|
| `customers.csv` | Full CRM re-export (100K rows); `change_fraction` records have 1–2 attributes changed (location, surname, email provider) |
| `campaigns.csv` | New campaigns only (CAMP_051+); ISO `start_date`/`end_date`; ~30% have NULL `end_date` |
| `sales.csv` | Quarter-scoped facts (~225K rows); natural dimension keys only (no `_sk`); log-normal amount distribution |
| `1_load_customers_2025.sql` | TRUNCATE + COPY into `normalized_staging.dim_customers` |
| `2_load_campaigns_2025.sql` | CREATE + COPY into `normalized_staging.dim_campaigns_2025` |
| `3_load_sales_2025.sql` | CREATE + COPY into `normalized_staging.fact_sales_2025` |

If `data/2024/dim_salespersons_cleaned.csv` exists, the generator uses the store-roster mapping to ensure every `(salesperson_id, store_id)` pair in the output is valid (i.e. the salesperson is assigned to that store). Falls back to unconstrained random sampling otherwise.

---

### `fix_source_data` — one-time integrity fix for 2024 source data

Fixes the original Kaggle dataset, where `salesperson_sk` and `store_sk` were assigned independently at random in the fact table. Adds a `store_sk` (home store) column to the salesperson dimension and expands the pool to allow realistic headcount variance.

```bash
poetry run python -m datagenteer.data.fix_source_data \
  --source-dir data/2024 \
  --target-count 2500 \
  --seed 6
```

| Argument | Default | Description |
|---|---|---|
| `--source-dir` | required | Path to 2024 CSV directory |
| `--target-count` | 2500 | Final salesperson pool size (was 2000) |
| `--seed` | 6 | RNG seed |
| `--attributes-dir` | `<source-dir>/../attributes` | Location of `surnames.csv` for new name generation |

**What it does:**
1. Reads `dim_salespersons.csv` and `dim_stores.csv`
2. Assigns each salesperson a home store using a lognormal headcount distribution (min 4 per store: 1 Manager + 1 of each non-manager role; extras distributed right-skewed)
3. Generates 500 new salesperson rows (SP02001–SP02500) to give stores headroom for variance
4. Resamples `salesperson_sk` in `fact_sales_normalized.csv` so every row's salesperson works at that row's store
5. Moves originals to `data/2024/.archive/`; writes cleaned outputs with `_cleaned` suffix

**Outputs in `data/2024/`:**

| File | Rows | Notes |
|---|---|---|
| `dim_salespersons_cleaned.csv` | 2500 | Adds `store_sk` column; new entries SP02001–SP02500 |
| `fact_sales_normalized_cleaned.csv` | 1M | `salesperson_sk` resampled; all other columns unchanged |

**Design notes:**
- Manager-store assignment is read from `dim_stores.store_manager_sk` (already correct in source; not modified)
- Non-manager roles are reassigned by slot order: slot 0 → Salesperson, 1 → Senior Salesperson, 2 → Sales Associate, then cycles
- Headcount distribution (with `--seed 6`, `--target-count 2500`): min=4, max=9, mean=5.0, std=0.76
- `fact_sales_denormalized.csv` is **deprecated** and not processed by this script

---

## Module files

```
src/datagenteer/data/
├── generate.py             # CLI: produce 2025 quarterly source data
├── fix_source_data.py      # CLI: one-time fix for 2024 salesperson-store integrity
├── _salesperson_store.py   # Store assignment logic; build_roster_from_csv() helper
├── _customers.py           # CRM re-export with controlled attribute drift
├── _campaigns.py           # New campaigns for target quarter
├── _facts.py               # Sales fact rows (quarter-scoped, natural keys)
├── _sql_writer.py          # SQL loading script generation
└── __init__.py
```

### `_salesperson_store.py`

Two public functions:

**`build_assignment(dim_salespersons, dim_stores, attributes_dir, target_count, rng)`**
Returns `(updated_salespersons_df, roster)` where `roster` is `{store_sk: [salesperson_sk, ...]}`. Called by `fix_source_data.py`.

**`build_roster_from_csv(salespersons_path, stores_path)`**
Reads the cleaned CSVs and returns `{store_id: [salesperson_id, ...]}` (natural keys). Called by `generate.py` to constrain 2025 fact generation.

### `_facts.py`

`generate(..., salesperson_roster=None)` — when `salesperson_roster` is provided (a `{store_id: [salesperson_id, ...]}` dict), salesperson sampling is conditioned on the already-sampled store. When `None`, falls back to unconstrained uniform random sampling.

Also resolves the source fact file name automatically: tries `fact_sales_normalized_cleaned.csv` before `fact_sales_normalized.csv` when computing the max sales ID for sequencing.

---

## 2024 vs 2025 schema differences

| Aspect | 2024 source | 2025 source |
|---|---|---|
| Surrogate keys | Present (`_sk` columns) | Absent — natural keys only |
| Customer segment | In `dim_customers.csv` | Omitted (warehouse-derived) |
| Campaign dates | `start_date_sk` / `end_date_sk` (integer FKs) | ISO date strings; `end_date` nullable |
| Salesperson dim | No store assignment | `store_sk` column (home store) |
| Fact amounts | Uniform 500–5000 | Log-normal (median ~1500, σ=0.7) |
