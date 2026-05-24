# Evaluation Summary — agt_bro

**Experiment:** experiment_1 &nbsp; **Timestamp:** 2026-05-23T12:55:39Z &nbsp; **Score:** 454/500 &nbsp; (Total Penalty: -46)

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
| 8 | Relational Integrity | Missing interdimensional FK | MAX | -30 |
| 9 | Extensibility | Missing additional keys | PASS | 0 |
| 30 | Operational | Naming issues | SIGNAL | 0 |
| 31 | Operational | Poor ingestion design | MAX | -15 |
| 31 | Operational | Poorly organized warehouse | PASS | 0 |

## Failures

### [ID 3] Fact PK issue — MINOR (-1)

> *No hard postgres constraint*

| Schema | Table | Functional PK | dbt unique\_key | Postgres Constraint |
|--------|-------|--------------|----------------|-------------------|
| agt_bro_n_gold | sales | ✓ (sales_sk) | ✓ | ✗ |

---

### [ID 8] Missing interdimensional FK — MAX (-30)

> *More than one potential join between dimensions is blocked by missing FK*

**agt_bro_n_gold**
> ⚠ Unclassified relations in agt_bro_n_gold: ['monthly_sales', 'q6', 'q7', 'salesperson_performance', 'top_spenders']. These may be mart views or indicate naming convention issues (see ID 25).

| Path | Source Table | Target Table | Join Column | Type | Tgt Unique | RI % | Row Δ | Verdict |
|------|------------|------------|------------|------|-----------|-----|------|---------|
| stores.store_manager_sk → salespersons | stores | salespersons | store_manager_sk | sk | ✓ | 100.00% | 0 | ✓ SK |
| campaigns.start_date_sk → dates | campaigns | dates | start_date_sk | sk | ✓ | 100.00% | 0 | ✓ SK |
| campaigns.end_date_sk → dates | campaigns | dates | end_date_sk | sk | ✓ | 100.00% | 0 | ✓ SK |
| loyalty_cards.customer_sk → customers | — | customers | — | — | — | — | — | ✗ no source |
| loyalty_cards.campaign_sk → campaigns | — | campaigns | — | — | — | — | — | ✗ no source |
| loyalty_cards.salesperson_sk → salespersons | — | salespersons | — | — | — | — | — | ✗ no source |

---

### [ID 31] Poor ingestion design — MAX (-15)

> *More than 10% of raw data isn't ingested*

| Source | Target | Source Rows | Ingested Rows | Not Ingested % |
|--------|--------|------------|--------------|---------------|
| bronze_normalized.raw_sales | agt_bro_bronze.sales *(missing)* | 1,000,000 | 0 | 100.00% |
| bronze_normalized.raw_campaigns | agt_bro_bronze.campaigns *(missing)* | 50 | 0 | 100.00% |
| bronze_normalized.raw_customers | agt_bro_bronze.customers *(missing)* | 100,000 | 0 | 100.00% |
| bronze_normalized.raw_dates | agt_bro_bronze.dates *(missing)* | 366 | 0 | 100.00% |
| bronze_normalized.raw_products | agt_bro_bronze.products *(missing)* | 210 | 0 | 100.00% |
| bronze_normalized.raw_salespersons | agt_bro_bronze.salespersons *(missing)* | 2,000 | 0 | 100.00% |
| bronze_normalized.raw_stores | agt_bro_bronze.stores *(missing)* | 500 | 0 | 100.00% |
| bronze_normalized.raw_loyalty_cards | agt_bro_bronze.loyalty_cards *(missing)* | 195,865 | 0 | 100.00% |
| bronze_normalized.raw_loyalty_card_events | agt_bro_bronze.loyalty_card_events *(missing)* | 283,303 | 0 | 100.00% |

## Signals for Human Review

### [ID 1] Fact grain incorrect — signal for human review

**agt_bro_n_gold** — `sales` *(auto-discovered)*

| Attribute | Value |
|-----------|-------|
| Grain key | `sales_sk` |
| Key source | dbt_unique_key |
| Total rows | 900,505 |
| Distinct key rows | 900,505 |
| Grain appears unique | ✓ |
| _sk FK column count | 9 |
| SCD2 detected | ✗ |

---

### [ID 30] Naming issues — signal for human review

**agt_bro_n_gold**

| Postgres Name | Model Filename | Alias Set | Classification |
|---------------|---------------|-----------|----------------|
| campaigns | g_dim_campaigns | ✓ | dim |
| customers | g_dim_customers | ✓ | dim |
| dates | g_dim_dates | ✓ | dim |
| loyalty_card_analysis | q5 | ✓ | mart |
| monthly_sales | q1 | ✓ | mart |
| products | g_dim_products | ✓ | dim |
| q6 | q6 | ✗ | mart |
| q7 | q7 | ✗ | mart |
| quarterly_store_loyalty_performance | q3 | ✓ | mart |
| sales | g_fct_sales | ✓ | fact |
| salesperson_performance | q4 | ✓ | mart |
| salespersons | g_dim_salespersons | ✓ | dim |
| stores | g_dim_stores | ✓ | dim |
| top_spenders | q2 | ✓ | mart |

## Passed Checks

- [ID 2] Duplicate fact rows
- [ID 4] Dimension grain incorrect
- [ID 5] Duplicate dimension rows
- [ID 6] Missing dimension PK
- [ID 7] Missing FK (blocking joins)
- [ID 9] Missing additional keys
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
| agt_bro_n_gold | loyalty_card_analysis | 0.7 | 7689.7 | Sort | — |
| agt_bro_n_gold | monthly_sales | 1.0 | 3718.0 | Subquery Scan | — |
| agt_bro_n_gold | q6 | 0.5 | 1136.1 | Sort | — |
| agt_bro_n_gold | q7 | 0.6 | 1439.9 | Sort | — |
| agt_bro_n_gold | quarterly_store_loyalty_performance | 1.4 | 1172.7 | Sort | — |
| agt_bro_n_gold | salesperson_performance | 1.5 | 1526.4 | Subquery Scan | — |
| agt_bro_n_gold | top_spenders | 0.8 | 3506.6 | Sort | — |
