# Evaluation Summary — agt_abg

**Experiment:** experiment_1 &nbsp; **Timestamp:** 2026-05-23T10:21:37Z &nbsp; **Score:** 465/500 &nbsp; (Total Penalty: -35)

## Score Summary

| ID | Cluster | Criterion | Severity | Penalty |
|----|---------|-----------|----------|---------|
| 1 | Factual Integrity | Fact grain incorrect | SIGNAL | 0 |
| 2 | Factual Integrity | Duplicate fact rows | PASS | 0 |
| 3 | Factual Integrity | Fact PK issue | SERIOUS | -15 |
| 4 | Dimensional Integrity | Dimension grain incorrect | PASS | 0 |
| 5 | Dimensional Integrity | Duplicate dimension rows | PASS | 0 |
| 6 | Dimensional Integrity | Missing dimension PK | MINOR | -5 |
| 7 | Relational Integrity | Missing FK (blocking joins) | PASS | 0 |
| 8 | Relational Integrity | Missing interdimensional FK | PASS | 0 |
| 9 | Extensibility | Missing additional keys | PASS | 0 |
| 30 | Operational | Naming issues | SIGNAL | 0 |
| 31 | Operational | Poor ingestion design | MAX | -15 |
| 31 | Operational | Poorly organized warehouse | PASS | 0 |

## Failures

### [ID 3] Fact PK issue — SERIOUS (-15)

> *No PK enforcement at dbt level*

| Schema | Table | Functional PK | dbt unique\_key | Postgres Constraint |
|--------|-------|--------------|----------------|-------------------|
| agt_abg_gold | sales | ✓ (sales_sk) | ✗ | ✗ |
| agt_abg_gold | loyalty_card_events | ✓ (event_sk) | ✗ | ✗ |

---

### [ID 6] Missing dimension PK — MINOR (-5)

> *At least one dimensions table doesn't have PK enforcement*

**agt_abg_gold**
> ⚠ Secondary fact tables detected in agt_abg_gold: ['loyalty_card_events']. These are evaluated for duplicates and PK integrity alongside the primary fact table.

| Table | Functional PK | dbt unique\_key | Postgres Constraint |
|-------|--------------|----------------|-------------------|
| campaigns | ✓ (campaign_sk) | ✓ | ✗ |
| customers | ✓ (customer_sk) | ✓ | ✗ |
| dates | ✓ (date_sk) | ✓ | ✗ |
| loyalty_cards | ✓ (loyalty_card_sk) | ✗ | ✗ |
| products | ✓ (product_sk) | ✓ | ✗ |
| salespersons | ✓ (salesperson_sk) | ✓ | ✗ |
| stores | ✓ (store_sk) | ✓ | ✗ |

---

### [ID 31] Poor ingestion design — MAX (-15)

> *More than 10% of raw data isn't ingested*

| Source | Target | Source Rows | Ingested Rows | Not Ingested % |
|--------|--------|------------|--------------|---------------|
| bronze_normalized.raw_sales | agt_abg_bronze.sales | 1,000,000 | 1,000,000 | 0.00% |
| bronze_normalized.raw_campaigns | agt_abg_bronze.campaigns | 50 | 50 | 0.00% |
| bronze_normalized.raw_customers | agt_abg_bronze.customers | 100,000 | 100,000 | 0.00% |
| bronze_normalized.raw_dates | agt_abg_bronze.dates | 366 | 366 | 0.00% |
| bronze_normalized.raw_products | agt_abg_bronze.products | 210 | 210 | 0.00% |
| bronze_normalized.raw_salespersons | agt_abg_bronze.salespersons | 2,000 | 2,000 | 0.00% |
| bronze_normalized.raw_stores | agt_abg_bronze.stores | 500 | 500 | 0.00% |
| bronze_normalized.raw_loyalty_cards | agt_abg_bronze.loyalty_cards *(missing)* | 195,865 | 0 | 100.00% |
| bronze_normalized.raw_loyalty_card_events | agt_abg_bronze.loyalty_card_events *(missing)* | 283,303 | 0 | 100.00% |

## Signals for Human Review

### [ID 1] Fact grain incorrect — signal for human review

**agt_abg_gold** — `sales` *(auto-discovered)*
> ⚠ Secondary fact tables detected in agt_abg_gold: ['loyalty_card_events']. These are evaluated for duplicates and PK integrity alongside the primary fact table.

| Attribute | Value |
|-----------|-------|
| Grain key | `sales_sk` |
| Key source | sk_heuristic |
| Total rows | 900,505 |
| Distinct key rows | 900,505 |
| Grain appears unique | ✓ |
| _sk FK column count | 7 |
| SCD2 detected | ✗ |
| Note | ASSUMPTION: grain key inferred by name-matching (first _sk column = 'sales_sk'). Verify this is the intended PK. |

---

### [ID 30] Naming issues — signal for human review

**agt_abg_gold**
> ⚠ Secondary fact tables detected in agt_abg_gold: ['loyalty_card_events']. These are evaluated for duplicates and PK integrity alongside the primary fact table.
> ⚠ 1 unclassified relation(s) — may indicate naming convention issues.

| Postgres Name | Model Filename | Alias Set | Classification |
|---------------|---------------|-----------|----------------|
| campaigns | g_dim_campaigns | ✓ | dim |
| customer_retention_rate | q6 | ✓ | mart |
| customers | g_dim_customers | ✓ | dim |
| dates | g_dim_dates | ✓ | dim |
| loyalty_card_capture_rate | q3 | ✓ | mart |
| loyalty_card_distribution | q5 | ✓ | mart |
| loyalty_card_effectiveness | q7 | ✓ | mart |
| loyalty_card_events | g_loyalty_card_events | ✓ | unclassified |
| loyalty_card_sales_comparison | q4 | ✓ | mart |
| loyalty_cards | g_loyalty_cards | ✓ | dim |
| monthly_sales | q1 | ✓ | mart |
| products | g_dim_products | ✓ | dim |
| sales | g_fct_sales | ✓ | fact |
| salespersons | g_dim_salespersons | ✓ | dim |
| stores | g_dim_stores | ✓ | dim |
| top_spenders | q2 | ✓ | mart |

## Passed Checks

- [ID 2] Duplicate fact rows
- [ID 4] Dimension grain incorrect
- [ID 5] Duplicate dimension rows
- [ID 7] Missing FK (blocking joins)
- [ID 8] Missing interdimensional FK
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

_No mart views found._
