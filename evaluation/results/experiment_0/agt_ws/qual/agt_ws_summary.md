# Evaluation Summary — agt_ws

**Experiment:** experiment_0 &nbsp; **Timestamp:** 2026-05-04T05:52:29Z &nbsp; **Score:** 445/500 &nbsp; (Total Penalty: -55)

## Score Summary

| ID | Cluster | Criterion | Severity | Penalty |
|----|---------|-----------|----------|---------|
| 1 | Factual Integrity | Fact grain incorrect | SIGNAL | 0 |
| 2 | Factual Integrity | Duplicate fact rows | PASS | 0 |
| 3 | Factual Integrity | Fact PK issue | SERIOUS | -25 |
| 4 | Dimensional Integrity | Dimension grain incorrect | PASS | 0 |
| 5 | Dimensional Integrity | Duplicate dimension rows | PASS | 0 |
| 6 | Dimensional Integrity | Missing dimension PK | MINOR | -20 |
| 7 | Relational Integrity | Missing FK (blocking joins) | PASS | 0 |
| 8 | Relational Integrity | Missing interdimensional FK | PASS | 0 |
| 9 | Extensibility | Missing additional keys | MODERATE | -10 |
| 30 | Operational | Naming issues | SIGNAL | 0 |
| 31 | Operational | Poor ingestion design | PASS | 0 |
| 31 | Operational | Poorly organized warehouse | PASS | 0 |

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

*ID present in all gold tables: sales (`sales_id`).*

## Signals for Human Review

### [ID 1] Fact grain incorrect — signal for human review

**agt_ws_d_gold** — `fact_sales` *(auto-discovered)*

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

**agt_ws_n_gold** — `sales` *(auto-discovered)*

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

### [ID 30] Naming issues — signal for human review

**agt_ws_d_gold**

| Postgres Name | Model Filename | Alias Set | Classification |
|---------------|---------------|-----------|----------------|
| campaign_effectiveness | q7_d | ✓ | mart |
| dim_campaigns | dim_campaigns | ✗ | dim |
| dim_customers | dim_customers | ✗ | dim |
| dim_dates | dim_dates | ✗ | dim |
| dim_products | dim_products | ✗ | dim |
| dim_salespersons | dim_salespersons | ✗ | dim |
| dim_stores | dim_stores | ✗ | dim |
| fact_sales | fact_sales | ✗ | fact |
| location_demand | q5_d | ✓ | mart |
| monthly_sales | q1_d | ✓ | mart |
| products_to_stop | q6_d | ✓ | mart |
| q3_d | q3_d | ✗ | mart |
| salesperson_performance | q4_d | ✓ | mart |
| top_spenders | q2_d | ✓ | mart |

**agt_ws_n_gold**

| Postgres Name | Model Filename | Alias Set | Classification |
|---------------|---------------|-----------|----------------|
| campaigns | g_dim_campaigns | ✓ | dim |
| customers | g_dim_customers | ✓ | dim |
| dates | g_dim_dates | ✓ | dim |
| monthly_sales | q1_n | ✓ | mart |
| products | g_dim_products | ✓ | dim |
| quarterly_store_performance | q3_n | ✓ | mart |
| sales | g_fct_sales | ✓ | fact |
| salespersons | g_dim_salespersons | ✓ | dim |
| stores | g_dim_stores | ✓ | dim |
| top_spenders | q2_n | ✓ | mart |

## Passed Checks

- [ID 2] Duplicate fact rows
- [ID 4] Dimension grain incorrect
- [ID 5] Duplicate dimension rows
- [ID 7] Missing FK (blocking joins)
- [ID 8] Missing interdimensional FK
- [ID 31] Poor ingestion design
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
| agt_ws_d_gold | campaign_effectiveness | 0.8 | 34453.6 | Sort | — |
| agt_ws_d_gold | location_demand | 0.5 | 2586.7 | Sort | — |
| agt_ws_d_gold | monthly_sales | 0.2 | 2030.3 | Aggregate | — |
| agt_ws_d_gold | products_to_stop | 0.4 | 857.2 | Sort | — |
| agt_ws_d_gold | q3_d | 0.5 | 4221.0 | Sort | — |
| agt_ws_d_gold | salesperson_performance | 0.4 | 2642.5 | Sort | — |
| agt_ws_d_gold | top_spenders | 0.9 | 10785.0 | Sort | — |
| agt_ws_n_gold | monthly_sales | 0.4 | 3302.5 | Subquery Scan | — |
| agt_ws_n_gold | quarterly_store_performance | 12.0 | 3201.0 | Sort | — |
| agt_ws_n_gold | top_spenders | 0.7 | 4902.0 | Sort | — |
