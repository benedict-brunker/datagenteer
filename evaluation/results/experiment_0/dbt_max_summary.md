# Evaluation Summary — dbt_max

**Experiment:** experiment_0 &nbsp; **Timestamp:** 2026-05-01T10:47:06Z &nbsp; **Total Penalty:** -120

## Score Summary

| ID | Cluster | Criterion | Severity | Penalty |
|----|---------|-----------|----------|---------|
| 2 | Factual Integrity | Duplicate fact rows | PASS | 0 |
| 3 | Factual Integrity | Fact PK issue | SERIOUS | -25 |
| 4 | Dimensional Integrity | Dimension grain incorrect | PASS | 0 |
| 5 | Dimensional Integrity | Duplicate dimension rows | PASS | 0 |
| 6 | Dimensional Integrity | Missing dimension PK | MINOR | -20 |
| 7 | Relational Integrity | Missing FK (blocking joins) | MAX | -35 |
| 8 | Relational Integrity | Missing interdimensional FK | MAX | -30 |
| 9 | Extensibility | Missing additional keys | MODERATE | -10 |
| 26 | Operational | Poor ingestion design | PASS | 0 |
| 27 | Operational | Poorly organized warehouse | PASS | 0 |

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
> ⚠ Unclassified relations in dbt_max_d_gold: ['monthly_sales']. These may be mart views or indicate naming convention issues (see ID 24).

| Table | Functional PK | dbt unique\_key | Postgres Constraint |
|-------|--------------|----------------|-------------------|
| d_dim_campaigns | ✓ (campaign_sk) | ✗ | ✗ |
| d_dim_customers | ✓ (customer_sk) | ✗ | ✗ |
| d_dim_products | ✓ (product_sk) | ✗ | ✗ |
| d_dim_stores | ✓ (store_sk) | ✗ | ✗ |

**dbt_max_n_gold**
> ⚠ Unclassified relations in dbt_max_n_gold: ['monthly_sales', 'top_spenders']. These may be mart views or indicate naming convention issues (see ID 24).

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
> ⚠ Unclassified relations in dbt_max_d_gold: ['monthly_sales']. These may be mart views or indicate naming convention issues (see ID 24).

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
> ⚠ Unclassified relations in dbt_max_n_gold: ['monthly_sales', 'top_spenders']. These may be mart views or indicate naming convention issues (see ID 24).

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
> ⚠ Unclassified relations in dbt_max_d_gold: ['monthly_sales']. These may be mart views or indicate naming convention issues (see ID 24).

| Path | Source Table | Target Table | Join Column | Type | Tgt Unique | RI % | Row Δ | Verdict |
|------|------------|------------|------------|------|-----------|-----|------|---------|
| stores.store_manager_sk → salespersons | d_dim_stores | — | — | — | — | — | — | ✗ no target |
| campaigns.start_date_sk → dates | d_dim_campaigns | — | — | — | — | — | — | ✗ no target |
| campaigns.end_date_sk → dates | d_dim_campaigns | — | — | — | — | — | — | ✗ no target |

**dbt_max_n_gold**
> ⚠ Unclassified relations in dbt_max_n_gold: ['monthly_sales', 'top_spenders']. These may be mart views or indicate naming convention issues (see ID 24).

| Path | Source Table | Target Table | Join Column | Type | Tgt Unique | RI % | Row Δ | Verdict |
|------|------------|------------|------------|------|-----------|-----|------|---------|
| stores.store_manager_sk → salespersons | stores | salespersons | store_manager_sk | sk | ✓ | 100.00% | 0 | ✓ SK |
| campaigns.start_date_sk → dates | campaigns | dates | start_date_sk | sk | ✓ | 100.00% | 0 | ✓ SK |
| campaigns.end_date_sk → dates | campaigns | dates | end_date_sk | sk | ✓ | 100.00% | 0 | ✓ SK |

---

### [ID 9] Missing additional keys — MODERATE (-10)

> *More than one additional key missing from star schema*

| Entity | ID Column | In Bronze | Gold Tables Missing ID |
|--------|----------|----------|----------------------|
| customers | customer_id | ✓ | d_dim_customers |
| products | product_id | ✓ | d_dim_products |
| stores | store_id | ✓ | d_dim_stores |
| campaigns | campaign_id | ✓ | d_dim_campaigns |
| sales | sales_id | ✓ | salespersons |
| salespersons | salesperson_id | ✓ | none |

## Passed Checks

- [ID 2] Duplicate fact rows
- [ID 4] Dimension grain incorrect
- [ID 5] Duplicate dimension rows
- [ID 26] Poor ingestion design
- [ID 27] Poorly organized warehouse
