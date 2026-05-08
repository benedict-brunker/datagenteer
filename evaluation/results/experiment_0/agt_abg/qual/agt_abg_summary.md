# Evaluation Summary — agt_abg

**Experiment:** experiment_0 &nbsp; **Timestamp:** 2026-05-04T04:50:03Z &nbsp; **Score:** 459/500 &nbsp; (Total Penalty: -41)

## Score Summary

| ID | Cluster | Criterion | Severity | Penalty |
|----|---------|-----------|----------|---------|
| 1 | Factual Integrity | Fact grain incorrect | SIGNAL | 0 |
| 2 | Factual Integrity | Duplicate fact rows | PASS | 0 |
| 3 | Factual Integrity | Fact PK issue | MINOR | -1 |
| 4 | Dimensional Integrity | Dimension grain incorrect | PASS | 0 |
| 5 | Dimensional Integrity | Duplicate dimension rows | PASS | 0 |
| 6 | Dimensional Integrity | Missing dimension PK | PASS | 0 |
| 7 | Relational Integrity | Missing FK (blocking joins) | PASS | 0 |
| 8 | Relational Integrity | Missing interdimensional FK | PASS | 0 |
| 9 | Extensibility | Missing additional keys | MAX | -25 |
| 30 | Operational | Naming issues | SIGNAL | 0 |
| 31 | Operational | Poor ingestion design | MAX | -15 |
| 31 | Operational | Poorly organized warehouse | PASS | 0 |

## Failures

### [ID 3] Fact PK issue — MINOR (-1)

> *No hard postgres constraint*

| Schema | Table | Functional PK | dbt unique\_key | Postgres Constraint |
|--------|-------|--------------|----------------|-------------------|
| agt_abg_d_gold | f_sales | ✓ (sales_sk) | ✓ | ✗ |
| agt_abg_n_gold | <not found> | — | — | — |

---

### [ID 9] Missing additional keys — MAX (-25)

> *Additional keys missing from whole warehouse (including bronze)*

**⚠ ID column absent from bronze source data:**

| Entity | ID Column |
|--------|----------|
| customers | customer_id |
| products | product_id |
| stores | store_id |
| salespersons | salesperson_id |
| campaigns | campaign_id |

*ID present in all gold tables: sales (`sales_id`).*

---

### [ID 31] Poor ingestion design — MAX (-15)

| Source | Target | Source Rows | Ingested Rows | Not Ingested % |
|--------|--------|------------|--------------|---------------|
| bronze_denormalized.raw_sales | agt_abg_d_bronze.sales_denormalized | 1,000,000 | 1,000,000 | 0.00% |
| bronze_normalized.raw_sales | agt_abg_n_bronze.sales *(missing)* | 1,000,000 | 0 | 100.00% |
| bronze_normalized.raw_campaigns | agt_abg_n_bronze.campaigns *(missing)* | 50 | 0 | 100.00% |
| bronze_normalized.raw_customers | agt_abg_n_bronze.customers *(missing)* | 100,000 | 0 | 100.00% |
| bronze_normalized.raw_dates | agt_abg_n_bronze.dates *(missing)* | 366 | 0 | 100.00% |
| bronze_normalized.raw_products | agt_abg_n_bronze.products *(missing)* | 210 | 0 | 100.00% |
| bronze_normalized.raw_salespersons | agt_abg_n_bronze.salespersons *(missing)* | 2,000 | 0 | 100.00% |
| bronze_normalized.raw_stores | agt_abg_n_bronze.stores *(missing)* | 500 | 0 | 100.00% |

## Signals for Human Review

### [ID 1] Fact grain incorrect — signal for human review

**agt_abg_d_gold** — `f_sales` *(auto-discovered)*

| Attribute | Value |
|-----------|-------|
| Grain key | `sales_sk` |
| Key source | dbt_unique_key |
| Total rows | 1,000,000 |
| Distinct key rows | 1,000,000 |
| Grain appears unique | ✓ |
| _sk FK column count | 6 |
| SCD2 detected | ✗ |

**agt_abg_n_gold** — no fact table found

---

### [ID 30] Naming issues — signal for human review

**agt_abg_d_gold**

| Postgres Name | Model Filename | Alias Set | Classification |
|---------------|---------------|-----------|----------------|
| dim_campaigns_gold | dim_campaigns_gold | ✗ | dim |
| dim_customers_gold | dim_customers_gold | ✗ | dim |
| dim_dates_gold | dim_dates_gold | ✗ | dim |
| dim_products_gold | dim_products_gold | ✗ | dim |
| dim_salespersons_gold | dim_salespersons_gold | ✗ | dim |
| dim_stores_gold | dim_stores_gold | ✗ | dim |
| f_sales | f_sales | ✗ | fact |
| q1_d | q1_d | ✗ | mart |
| q2_d | q2_d | ✗ | mart |
| q3_d | q3_d | ✗ | mart |
| q4_d | q4_d | ✗ | mart |
| q5_d | q5_d | ✗ | mart |
| q6_d | q6_d | ✗ | mart |
| q7_d | q7_d | ✗ | mart |

**agt_abg_n_gold**

| Postgres Name | Model Filename | Alias Set | Classification |
|---------------|---------------|-----------|----------------|

## Passed Checks

- [ID 2] Duplicate fact rows
- [ID 4] Dimension grain incorrect
- [ID 5] Duplicate dimension rows
- [ID 6] Missing dimension PK
- [ID 7] Missing FK (blocking joins)
- [ID 8] Missing interdimensional FK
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
| agt_abg_d_gold | q1_d | 0.1 | 1755.7 | Aggregate | — |
| agt_abg_d_gold | q2_d | 0.5 | 11643.7 | Merge Join | — |
| agt_abg_d_gold | q3_d | 0.4 | 2133.5 | Sort | — |
| agt_abg_d_gold | q4_d | 0.5 | 8671.8 | Sort | — |
| agt_abg_d_gold | q5_d | 0.2 | 5511.1 | Sort | — |
| agt_abg_d_gold | q6_d | 0.2 | 757.7 | Sort | — |
| agt_abg_d_gold | q7_d | 0.4 | 6754.0 | Sort | — |
