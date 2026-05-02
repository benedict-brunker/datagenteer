# Evaluation Summary — agt_ws

**Experiment:** experiment_0 &nbsp; **Timestamp:** 2026-05-02T01:49:11Z &nbsp; **Total Penalty:** -55

## Score Summary

| ID | Cluster | Criterion | Severity | Penalty |
|----|---------|-----------|----------|---------|
| 2 | Factual Integrity | Duplicate fact rows | PASS | 0 |
| 3 | Factual Integrity | Fact PK issue | SERIOUS | -25 |
| 4 | Dimensional Integrity | Dimension grain incorrect | PASS | 0 |
| 5 | Dimensional Integrity | Duplicate dimension rows | PASS | 0 |
| 6 | Dimensional Integrity | Missing dimension PK | MINOR | -20 |
| 7 | Relational Integrity | Missing FK (blocking joins) | PASS | 0 |
| 8 | Relational Integrity | Missing interdimensional FK | PASS | 0 |
| 9 | Extensibility | Missing additional keys | MODERATE | -10 |
| 26 | Operational | Poor ingestion design | PASS | 0 |
| 27 | Operational | Poorly organized warehouse | PASS | 0 |

## Failures

### [ID 3] Fact PK issue — SERIOUS (-25)

> *No PK enforcement at dbt level*

| Schema | Table | Functional PK | dbt unique\_key | Postgres Constraint |
|--------|-------|--------------|----------------|-------------------|
| agt_ws_d_gold | fact_sales | ✓ (sales_sk) | ✗ | ✗ |
| agt_ws_n_gold | sales | ✓ (sales_sk) | ✓ | ✗ |

---

### [ID 6] Missing dimension PK — MINOR (-20)

> *At least one dimensions table doesn't have PK enforcement*

**agt_ws_d_gold**

| Table | Functional PK | dbt unique\_key | Postgres Constraint |
|-------|--------------|----------------|-------------------|
| dim_campaigns | ✓ (campaign_sk) | ✗ | ✗ |
| dim_customers | ✓ (customer_sk) | ✗ | ✗ |
| dim_dates | ✓ (date_sk) | ✗ | ✗ |
| dim_products | ✓ (product_sk) | ✗ | ✗ |
| dim_salespersons | ✓ (salesperson_sk) | ✗ | ✗ |
| dim_stores | ✓ (store_sk) | ✗ | ✗ |
| products_to_stop | ✓ | ✗ | ✗ |

**agt_ws_n_gold**

| Table | Functional PK | dbt unique\_key | Postgres Constraint |
|-------|--------------|----------------|-------------------|
| campaigns | ✓ (campaign_sk) | ✓ | ✗ |
| customers | ✓ (customer_sk) | ✓ | ✗ |
| dates | ✓ (date_sk) | ✓ | ✗ |
| products | ✓ (product_sk) | ✓ | ✗ |
| salespersons | ✓ (salesperson_sk) | ✓ | ✗ |
| stores | ✓ (store_sk) | ✓ | ✗ |

---

### [ID 9] Missing additional keys — MODERATE (-10)

> *More than one additional key missing from star schema*

| Entity | ID Column | Gold Tables Missing ID |
|--------|----------|-----------------------|
| customers | customer_id | dim_customers |
| products | product_id | dim_products, products_to_stop |
| stores | store_id | dim_stores |
| salespersons | salesperson_id | dim_salespersons |
| campaigns | campaign_id | dim_campaigns |
| sales | sales_id | dim_salespersons, salespersons |

## Passed Checks

- [ID 2] Duplicate fact rows
- [ID 4] Dimension grain incorrect
- [ID 5] Duplicate dimension rows
- [ID 7] Missing FK (blocking joins)
- [ID 8] Missing interdimensional FK
- [ID 26] Poor ingestion design
- [ID 27] Poorly organized warehouse
