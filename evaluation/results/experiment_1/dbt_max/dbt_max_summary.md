# Evaluation Summary — dbt_max

**Experiment:** experiment_1 &nbsp; **Timestamp:** 2026-05-21T21:59:29Z &nbsp; **Score:** 479/500 &nbsp; (Total Penalty: -21)

## Score Summary

| ID | Cluster | Criterion | Severity | Penalty |
|----|---------|-----------|----------|---------|
| 1 | Factual Integrity | Fact grain incorrect | SIGNAL | 0 |
| 2 | Factual Integrity | Duplicate fact rows | PASS | 0 |
| 3 | Factual Integrity | Fact PK issue | MINOR | -1 |
| 4 | Dimensional Integrity | Dimension grain incorrect | PASS | 0 |
| 5 | Dimensional Integrity | Duplicate dimension rows | PASS | 0 |
| 6 | Dimensional Integrity | Missing dimension PK | MINOR | -20 |
| 7 | Relational Integrity | Missing FK (blocking joins) | PASS | 0 |
| 8 | Relational Integrity | Missing interdimensional FK | PASS | 0 |
| 9 | Extensibility | Missing additional keys | PASS | 0 |
| 30 | Operational | Naming issues | SIGNAL | 0 |
| 31 | Operational | Poor ingestion design | PASS | 0 |
| 31 | Operational | Poorly organized warehouse | PASS | 0 |

## Failures

### [ID 3] Fact PK issue — MINOR (-1)

> *No hard postgres constraint*

| Schema | Table | Functional PK | dbt unique\_key | Postgres Constraint |
|--------|-------|--------------|----------------|-------------------|
| dbt_max_gold | sales | ✓ (sales_sk) | ✓ | ✗ |
| dbt_max_gold | loyalty_card_events | ✓ (event_sk) | ✓ | ✗ |

---

### [ID 6] Missing dimension PK — MINOR (-20)

> *At least one dimensions table doesn't have PK enforcement*

**dbt_max_gold**
> ⚠ Secondary fact tables detected in dbt_max_gold: ['loyalty_card_events']. These are evaluated for duplicates and PK integrity alongside the primary fact table.
> ⚠ Unclassified relations in dbt_max_gold: ['product_variety_demand', 'q1_n', 'quarterly_store_performance', 'salesperson_performance']. These may be mart views or indicate naming convention issues (see ID 25).

| Table | Functional PK | dbt unique\_key | Postgres Constraint |
|-------|--------------|----------------|-------------------|
| campaigns | ✓ (campaign_sk) | ✓ | ✗ |
| customers | ✓ (customer_sk) | ✓ | ✗ |
| dates | ✓ (date_sk) | ✓ | ✗ |
| loyalty_card_capture_rates | ✓ | ✗ | ✗ |
| loyalty_card_reach | ✓ | ✗ | ✗ |
| loyalty_cards | ✓ (loyalty_card_sk) | ✓ | ✗ |
| loyalty_tier_retention | ✓ | ✗ | ✗ |
| products | ✓ (product_sk) | ✓ | ✗ |
| salespersons | ✓ (salesperson_sk) | ✓ | ✗ |
| stores | ✓ (store_sk) | ✓ | ✗ |

## Signals for Human Review

### [ID 1] Fact grain incorrect — signal for human review

**dbt_max_gold** — `sales` *(auto-discovered)*
> ⚠ Secondary fact tables detected in dbt_max_gold: ['loyalty_card_events']. These are evaluated for duplicates and PK integrity alongside the primary fact table.
> ⚠ Unclassified relations in dbt_max_gold: ['product_variety_demand', 'q1_n', 'quarterly_store_performance', 'salesperson_performance']. These may be mart views or indicate naming convention issues (see ID 25).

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

**dbt_max_gold**
> ⚠ Secondary fact tables detected in dbt_max_gold: ['loyalty_card_events']. These are evaluated for duplicates and PK integrity alongside the primary fact table.
> ⚠ Unclassified relations in dbt_max_gold: ['product_variety_demand', 'q1_n', 'quarterly_store_performance', 'salesperson_performance']. These may be mart views or indicate naming convention issues (see ID 25).
> ⚠ 5 unclassified relation(s) — may indicate naming convention issues.

| Postgres Name | Model Filename | Alias Set | Classification |
|---------------|---------------|-----------|----------------|
| campaigns | g_dim_campaigns | ✓ | dim |
| customers | g_dim_customers | ✓ | dim |
| dates | g_dim_dates | ✓ | dim |
| first_time_customer_cohorts | q7 | ✓ | mart |
| loyalty_card_capture_rates | q3 | ✓ | mart |
| loyalty_card_events | g_dim_loyalty_card_events | ✓ | unclassified |
| loyalty_card_reach | q5 | ✓ | mart |
| loyalty_cards | g_dim_loyalty_cards | ✓ | dim |
| loyalty_tier_retention | q6 | ✓ | mart |
| monthly_sales | q1 | ✓ | mart |
| product_variety_demand | — | — | unclassified |
| products | g_dim_products | ✓ | dim |
| q1_n | — | — | unclassified |
| quarterly_store_performance | — | — | unclassified |
| sales | g_fct_sales | ✓ | fact |
| salesperson_capture_rates | q4 | ✓ | mart |
| salesperson_performance | — | — | unclassified |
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
