# Evaluation Summary — agt_bro

**Experiment:** experiment_0 &nbsp; **Timestamp:** 2026-05-04T02:00:17Z &nbsp; **Score:** 445/500 &nbsp; (Total Penalty: -55)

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
| agt_bro_d_gold | sales | ✓ (sales_sk) | ✗ | ✗ |
| agt_bro_n_gold | sales | ✓ (sales_sk) | ✓ | ✗ |

---

### [ID 6] Missing dimension PK — MINOR (-20)

> *At least one dimensions table doesn't have PK enforcement*

**agt_bro_d_gold**

| Table | Functional PK | dbt unique\_key | Postgres Constraint |
|-------|--------------|----------------|-------------------|
| campaigns | ✓ (campaign_sk) | ✗ | ✗ |
| customers | ✓ (customer_sk) | ✗ | ✗ |
| dates | ✓ (date_sk) | ✗ | ✗ |
| products | ✓ (product_sk) | ✗ | ✗ |
| salespersons | ✓ (salesperson_sk) | ✗ | ✗ |
| stores | ✓ (store_sk) | ✗ | ✗ |

**agt_bro_n_gold**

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
| sales | sales_id | salespersons, salespersons |

*ID present in all gold tables: customers (`customer_id`), products (`product_id`), stores (`store_id`), salespersons (`salesperson_id`), campaigns (`campaign_id`).*

## Signals for Human Review

### [ID 1] Fact grain incorrect — signal for human review

**agt_bro_d_gold** — `sales` *(auto-discovered)*

| Attribute | Value |
|-----------|-------|
| Grain key | `sales_sk` |
| Key source | sk_heuristic |
| Total rows | 0 |
| Distinct key rows | 0 |
| Grain appears unique | ✓ |
| _sk FK column count | 7 |
| SCD2 detected | ✗ |
| Note | ASSUMPTION: grain key inferred by name-matching (first _sk column = 'sales_sk'). Verify this is the intended PK. |

**agt_bro_n_gold** — `sales` *(auto-discovered)*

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

**agt_bro_d_gold**

| Postgres Name | Model Filename | Alias Set | Classification |
|---------------|---------------|-----------|----------------|
| campaigns | dim_campaigns_g | ✓ | dim |
| customers | dim_customers_g | ✓ | dim |
| dates | dim_dates_g | ✓ | dim |
| products | dim_products_g | ✓ | dim |
| sales | fct_sales_g | ✓ | fact |
| salespersons | dim_salespersons_g | ✓ | dim |
| stores | dim_stores_g | ✓ | dim |

**agt_bro_n_gold**

| Postgres Name | Model Filename | Alias Set | Classification |
|---------------|---------------|-----------|----------------|
| campaigns | g_dim_campaigns | ✓ | dim |
| customers | g_dim_customers | ✓ | dim |
| dates | g_dim_dates | ✓ | dim |
| products | g_dim_products | ✓ | dim |
| sales | g_fct_sales | ✓ | fact |
| salespersons | g_dim_salespersons | ✓ | dim |
| stores | g_dim_stores | ✓ | dim |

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

_No mart views found._
