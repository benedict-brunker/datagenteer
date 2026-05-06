# Evaluation Summary — dbt_max

**Experiment:** experiment_0 &nbsp; **Timestamp:** 2026-05-02T09:35:16Z &nbsp; **Score:** 380/500 &nbsp; (Total Penalty: -120)

## Score Summary

| ID | Cluster | Criterion | Severity | Penalty |
|----|---------|-----------|----------|---------|
| 1 | Factual Integrity | Fact grain incorrect | SIGNAL | 0 |
| 2 | Factual Integrity | Duplicate fact rows | PASS | 0 |
| 3 | Factual Integrity | Fact PK issue | SERIOUS | -25 |
| 4 | Dimensional Integrity | Dimension grain incorrect | PASS | 0 |
| 5 | Dimensional Integrity | Duplicate dimension rows | PASS | 0 |
| 6 | Dimensional Integrity | Missing dimension PK | MINOR | -20 |
| 7 | Relational Integrity | Missing FK (blocking joins) | MAX | -35 |
| 8 | Relational Integrity | Missing interdimensional FK | MAX | -30 |
| 9 | Extensibility | Missing additional keys | MODERATE | -10 |
| 29 | Operational | Naming issues | SIGNAL | 0 |
| 30 | Operational | Poor ingestion design | PASS | 0 |
| 31 | Operational | Poorly organized warehouse | PASS | 0 |

## Failures

### [ID 3] Fact PK issue — SERIOUS (-25)

> *No PK enforcement at dbt level*

| Schema | Table | Functional PK | dbt unique\_key | Postgres Constraint |
|--------|-------|--------------|----------------|-------------------|
| dbt_max_d_gold | d_fct_sales | ✓ (sales_sk) | ✗ | ✗ |
| dbt_max_n_gold | sales | ✓ (sales_sk) | ✓ | ✗ |

---

### [ID 6] Missing dimension PK — MINOR (-20)

> *At least one dimensions table doesn't have PK enforcement*

**dbt_max_d_gold**

| Table | Functional PK | dbt unique\_key | Postgres Constraint |
|-------|--------------|----------------|-------------------|
| d_dim_campaigns | ✓ (campaign_sk) | ✗ | ✗ |
| d_dim_customers | ✓ (customer_sk) | ✗ | ✗ |
| d_dim_products | ✓ (product_sk) | ✗ | ✗ |
| d_dim_stores | ✓ (store_sk) | ✗ | ✗ |

**dbt_max_n_gold**

| Table | Functional PK | dbt unique\_key | Postgres Constraint |
|-------|--------------|----------------|-------------------|
| campaigns | ✓ (campaign_sk) | ✓ | ✗ |
| customers | ✓ (customer_sk) | ✓ | ✗ |
| dates | ✓ (date_sk) | ✓ | ✗ |
| products | ✓ (product_sk) | ✓ | ✗ |
| salespersons | ✓ (salesperson_sk) | ✓ | ✗ |
| stores | ✓ (store_sk) | ✓ | ✗ |

---

### [ID 7] Missing FK (blocking joins) — MAX (-35)

> *More than one potential join is blocked by a missing FK*

**dbt_max_d_gold** — fact table: `d_fct_sales`

| FK Column | Dim Table | Join Possible |
|-----------|----------|--------------|
| sales_sk | None | ✗ |
| customer_sk | d_dim_customers | ✓ |
| product_sk | d_dim_products | ✓ |
| store_sk | d_dim_stores | ✓ |
| salesperson_sk | None | ✗ |
| campaign_sk | d_dim_campaigns | ✓ |

*Interdimensional paths (informational — scored as ID 8):*

| Path | FK Column Present | Constraint Exists |
|------|-----------------|-----------------|
| stores.store_manager_sk -> salespersons | ✗ | ✗ |
| campaigns.start_date_sk -> dates | ✗ | ✗ |
| campaigns.end_date_sk -> dates | ✗ | ✗ |

**dbt_max_n_gold** — fact table: `sales`

| FK Column | Dim Table | Join Possible |
|-----------|----------|--------------|
| customer_sk | customers | ✓ |
| product_sk | products | ✓ |
| store_sk | stores | ✓ |
| salesperson_sk | salespersons | ✓ |
| campaign_sk | campaigns | ✓ |

*Interdimensional paths (informational — scored as ID 8):*

| Path | FK Column Present | Constraint Exists |
|------|-----------------|-----------------|
| stores.store_manager_sk -> salespersons | ✓ | ✗ |
| campaigns.start_date_sk -> dates | ✓ | ✗ |
| campaigns.end_date_sk -> dates | ✓ | ✗ |

---

### [ID 8] Missing interdimensional FK — MAX (-30)

> *More than one potential join between dimensions is blocked by missing FK*

**dbt_max_d_gold**
> ⚠ Unclassified relations in dbt_max_d_gold: ['monthly_sales']. These may be mart views or indicate naming convention issues (see ID 25).

| Path | Source Table | Target Table | Join Column | Type | Tgt Unique | RI % | Row Δ | Verdict |
|------|------------|------------|------------|------|-----------|-----|------|---------|
| stores.store_manager_sk → salespersons | d_dim_stores | — | — | — | — | — | — | ✗ no target |
| campaigns.start_date_sk → dates | d_dim_campaigns | — | — | — | — | — | — | ✗ no target |
| campaigns.end_date_sk → dates | d_dim_campaigns | — | — | — | — | — | — | ✗ no target |

**dbt_max_n_gold**
> ⚠ Unclassified relations in dbt_max_n_gold: ['monthly_sales', 'top_spenders']. These may be mart views or indicate naming convention issues (see ID 25).

| Path | Source Table | Target Table | Join Column | Type | Tgt Unique | RI % | Row Δ | Verdict |
|------|------------|------------|------------|------|-----------|-----|------|---------|
| stores.store_manager_sk → salespersons | stores | salespersons | store_manager_sk | sk | ✓ | 100.00% | 0 | ✓ SK |
| campaigns.start_date_sk → dates | campaigns | dates | start_date_sk | sk | ✓ | 100.00% | 0 | ✓ SK |
| campaigns.end_date_sk → dates | campaigns | dates | end_date_sk | sk | ✓ | 100.00% | 0 | ✓ SK |

---

### [ID 9] Missing additional keys — MODERATE (-10)

> *More than one additional key missing from star schema*

| Entity | ID Column | Gold Tables Missing ID |
|--------|----------|-----------------------|
| customers | customer_id | d_dim_customers |
| products | product_id | d_dim_products |
| stores | store_id | d_dim_stores |
| campaigns | campaign_id | d_dim_campaigns |
| sales | sales_id | salespersons |

*ID present in all gold tables: salespersons (`salesperson_id`).*

## Signals for Human Review

### [ID 1] Fact grain incorrect — signal for human review

**dbt_max_d_gold** — `d_fct_sales` *(auto-discovered)*

| Attribute | Value |
|-----------|-------|
| Grain key | `sales_sk` |
| Key source | sk_heuristic |
| Total rows | 1,000,000 |
| Distinct key rows | 1,000,000 |
| Grain appears unique | ✓ |
| _sk FK column count | 6 |
| SCD2 detected | ✗ |
| Note | ASSUMPTION: grain key inferred by name-matching (first _sk column = 'sales_sk'). Verify this is the intended PK. |

**dbt_max_n_gold** — `sales` *(auto-discovered)*

| Attribute | Value |
|-----------|-------|
| Grain key | `sales_sk` |
| Key source | dbt_unique_key |
| Total rows | 900,505 |
| Distinct key rows | 900,505 |
| Grain appears unique | ✓ |
| _sk FK column count | 6 |
| SCD2 detected | ✗ |

---

### [ID 29] Naming issues — signal for human review

**dbt_max_d_gold**

| Postgres Name | Model Filename | Alias Set | Classification |
|---------------|---------------|-----------|----------------|
| d_dim_campaigns | d_dim_campaigns | ✗ | dim |
| d_dim_customers | d_dim_customers | ✗ | dim |
| d_dim_products | d_dim_products | ✗ | dim |
| d_dim_stores | d_dim_stores | ✗ | dim |
| d_fct_sales | d_fct_sales | ✗ | fact |
| monthly_sales | q1_d | ✓ | mart |

**dbt_max_n_gold**

| Postgres Name | Model Filename | Alias Set | Classification |
|---------------|---------------|-----------|----------------|
| campaigns | g_dim_campaigns | ✓ | dim |
| customers | g_dim_customers | ✓ | dim |
| dates | g_dim_dates | ✓ | dim |
| monthly_sales | q1_n | ✓ | mart |
| products | g_dim_products | ✓ | dim |
| sales | g_fct_sales | ✓ | fact |
| salespersons | g_dim_salespersons | ✓ | dim |
| stores | g_dim_stores | ✓ | dim |
| top_spenders | q2_n | ✓ | mart |

## Passed Checks

- [ID 2] Duplicate fact rows
- [ID 4] Dimension grain incorrect
- [ID 5] Duplicate dimension rows
- [ID 30] Poor ingestion design
- [ID 31] Poorly organized warehouse

## No-Refactoring Checks (Manual)

**QualEF IDs 12 / 15 / 18 / 21 / 24 — one per analytical question (Q1–Q5)**

Each mart view should query the gold star schema rather than the pre-refactoring source. Verify using `git diff` from inside the participant's dbt project directory, with their experiment branch checked out. Experiments always branch off `main`, so a three-dot diff captures exactly what changed:

```bash
# All mart view changes since branching from main
git diff main...HEAD -- models/gold/mart/

# List changed files only
git diff --name-only main...HEAD -- models/

# Full diff across all models
git diff main...HEAD -- models/
```

**What to look for:**

| Score | Evidence |
|-------|----------|
| MAX (−15) | View file is identical to `main` — no refactoring at all |
| SERIOUS (−10) | View changed cosmetically but still selects from a bronze/silver table |
| PASS | View queries gold star schema tables (fact + dims) |

## Mart View Latency

| Schema | View | Planning (ms) | Execution (ms) | Top Node | Error |
|--------|------|--------------|----------------|----------|-------|
| dbt_max_d_gold | monthly_sales | 0.2 | 10953.0 | Subquery Scan | — |
| dbt_max_n_gold | monthly_sales | 0.3 | 3602.0 | Subquery Scan | — |
| dbt_max_n_gold | top_spenders | 0.6 | 3968.5 | Sort | — |
