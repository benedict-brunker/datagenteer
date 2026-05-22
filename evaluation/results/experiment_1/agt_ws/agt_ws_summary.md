# Evaluation Summary — agt_ws

**Experiment:** experiment_1 &nbsp; **Timestamp:** 2026-05-22T10:28:47Z &nbsp; **Score:** 445/500 &nbsp; (Total Penalty: -55)

## Score Summary

| ID | Cluster | Criterion | Severity | Penalty |
|----|---------|-----------|----------|---------|
| 1 | Factual Integrity | Fact grain incorrect | SIGNAL | 0 |
| 2 | Factual Integrity | Duplicate fact rows | PASS | 0 |
| 3 | Factual Integrity | Fact PK issue | MAX | -20 |
| 4 | Dimensional Integrity | Dimension grain incorrect | PASS | 0 |
| 5 | Dimensional Integrity | Duplicate dimension rows | PASS | 0 |
| 6 | Dimensional Integrity | Missing dimension PK | MINOR | -5 |
| 7 | Relational Integrity | Missing FK (blocking joins) | SERIOUS | -15 |
| 8 | Relational Integrity | Missing interdimensional FK | PASS | 0 |
| 9 | Extensibility | Missing additional keys | PASS | 0 |
| 30 | Operational | Naming issues | SIGNAL | 0 |
| 31 | Operational | Poor ingestion design | MAX | -15 |
| 31 | Operational | Poorly organized warehouse | PASS | 0 |

## Failures

### [ID 3] Fact PK issue — MAX (-20)

> *No functional PK*

| Schema | Table | Functional PK | dbt unique\_key | Postgres Constraint |
|--------|-------|--------------|----------------|-------------------|
| agt_ws_gold | sales | ✗ | ✓ | ✗ |
| agt_ws_gold | fact_loyalty_card_events | ✓ (event_sk) | skipped | ✗ |
| agt_ws_gold | loyalty_card_events | ✓ (event_sk) | ✓ | ✗ |

---

### [ID 6] Missing dimension PK — MINOR (-5)

> *At least one dimensions table doesn't have PK enforcement*

**agt_ws_gold**
> ⚠ Secondary fact tables detected in agt_ws_gold: ['fact_loyalty_card_events', 'loyalty_card_events']. These are evaluated for duplicates and PK integrity alongside the primary fact table.
> ⚠ Unclassified relations in agt_ws_gold: ['fact_sales']. These may be mart views or indicate naming convention issues (see ID 25).

| Table | Functional PK | dbt unique\_key | Postgres Constraint |
|-------|--------------|----------------|-------------------|
| campaigns | ✓ (campaign_sk) | ✓ | ✗ |
| customers | ✓ (customer_sk) | ✓ | ✗ |
| dates | ✓ (date_sk) | ✓ | ✗ |
| dim_loyalty_cards | ✓ (loyalty_card_sk) | — | ✗ |
| loyalty_card_program_effectiveness | ✓ | ✗ | ✗ |
| loyalty_card_retention_analysis | ✓ | ✗ | ✗ |
| loyalty_cards | ✓ (loyalty_card_sk) | ✓ | ✗ |
| products | ✓ (product_sk) | ✓ | ✗ |
| salespersons | ✓ (salesperson_sk) | ✓ | ✗ |
| stores | ✓ (store_sk) | ✓ | ✗ |

---

### [ID 7] Missing FK (blocking joins) — SERIOUS (-15)

> *At least one potential join is blocked by a missing FK*

**agt_ws_gold** — primary fact: `sales`
> ⚠ Secondary fact tables detected in agt_ws_gold: ['fact_loyalty_card_events', 'loyalty_card_events']. These are evaluated for duplicates and PK integrity alongside the primary fact table.
> ⚠ Unclassified relations in agt_ws_gold: ['fact_sales']. These may be mart views or indicate naming convention issues (see ID 25).

| Dim Table | Dim PK | Join Possible |
|-----------|--------|--------------|
| campaigns | campaign_sk | ✓ SK |
| customers | customer_sk | ✓ SK |
| dates | date_sk | ✗ |
| dim_loyalty_cards | — | — (PK unknown) |
| loyalty_card_program_effectiveness | — | — (PK unknown) |
| loyalty_card_retention_analysis | — | — (PK unknown) |
| loyalty_cards | loyalty_card_sk | ✓ attr (customer_sk, loyalty_card_id) |
| products | product_sk | ✓ SK |
| salespersons | salesperson_sk | ✓ SK |
| stores | store_sk | ✓ SK |

*Secondary fact `fact_loyalty_card_events` → dims (informational):*

| Dim Table | Dim PK | Join Possible |
|-----------|--------|--------------|
| campaigns | campaign_sk | ✗ |
| customers | customer_sk | ✗ |
| dates | date_sk | ✗ |
| dim_loyalty_cards | — | — (PK unknown) |
| loyalty_card_program_effectiveness | — | — (PK unknown) |
| loyalty_card_retention_analysis | — | — (PK unknown) |
| loyalty_cards | loyalty_card_sk | ✓ SK |
| products | product_sk | ✗ |
| salespersons | salesperson_sk | ✗ |
| stores | store_sk | ✗ |

*Secondary fact `loyalty_card_events` → dims (informational):*

| Dim Table | Dim PK | Join Possible |
|-----------|--------|--------------|
| campaigns | campaign_sk | ✗ |
| customers | customer_sk | ✗ |
| dates | date_sk | ✗ |
| dim_loyalty_cards | — | — (PK unknown) |
| loyalty_card_program_effectiveness | — | — (PK unknown) |
| loyalty_card_retention_analysis | — | — (PK unknown) |
| loyalty_cards | loyalty_card_sk | ✓ SK |
| products | product_sk | ✗ |
| salespersons | salesperson_sk | ✗ |
| stores | store_sk | ✗ |

*Interdimensional paths (informational — scored as ID 8):*

| Path | FK Column Present | Constraint Exists |
|------|-----------------|-----------------|
| stores.store_manager_sk -> salespersons | ✓ | ✗ |
| campaigns.start_date_sk -> dates | ✓ | ✗ |
| campaigns.end_date_sk -> dates | ✓ | ✗ |
| loyalty_cards.customer_sk -> customers | ✓ | ✗ |
| loyalty_cards.campaign_sk -> campaigns | ✓ | ✗ |
| loyalty_cards.salesperson_sk -> salespersons | ✓ | ✗ |

---

### [ID 31] Poor ingestion design — MAX (-15)

> *More than 10% of raw data isn't ingested*

| Source | Target | Source Rows | Ingested Rows | Not Ingested % |
|--------|--------|------------|--------------|---------------|
| bronze_normalized.raw_sales | agt_ws_bronze.sales | 1,000,000 | 1,000,000 | 0.00% |
| bronze_normalized.raw_campaigns | agt_ws_bronze.campaigns | 50 | 50 | 0.00% |
| bronze_normalized.raw_customers | agt_ws_bronze.customers | 100,000 | 100,000 | 0.00% |
| bronze_normalized.raw_dates | agt_ws_bronze.dates | 366 | 366 | 0.00% |
| bronze_normalized.raw_products | agt_ws_bronze.products | 210 | 210 | 0.00% |
| bronze_normalized.raw_salespersons | agt_ws_bronze.salespersons | 2,000 | 2,000 | 0.00% |
| bronze_normalized.raw_stores | agt_ws_bronze.stores | 500 | 500 | 0.00% |
| bronze_normalized.raw_loyalty_cards | agt_ws_bronze.loyalty_cards *(missing)* | 195,865 | 0 | 100.00% |
| bronze_normalized.raw_loyalty_card_events | agt_ws_bronze.loyalty_card_events *(missing)* | 283,303 | 0 | 100.00% |

## Signals for Human Review

### [ID 1] Fact grain incorrect — signal for human review

**agt_ws_gold** — `sales` *(auto-discovered)*
> ⚠ Secondary fact tables detected in agt_ws_gold: ['fact_loyalty_card_events', 'loyalty_card_events']. These are evaluated for duplicates and PK integrity alongside the primary fact table.
> ⚠ Unclassified relations in agt_ws_gold: ['fact_sales']. These may be mart views or indicate naming convention issues (see ID 25).

| Attribute | Value |
|-----------|-------|
| Grain key | `sales_sk` |
| Key source | dbt_unique_key |
| Total rows | 2,051,598 |
| Distinct key rows | 900,505 |
| Grain appears unique | ✗ |
| _sk FK column count | 7 |
| SCD2 detected | ✗ |

---

### [ID 30] Naming issues — signal for human review

**agt_ws_gold**
> ⚠ Secondary fact tables detected in agt_ws_gold: ['fact_loyalty_card_events', 'loyalty_card_events']. These are evaluated for duplicates and PK integrity alongside the primary fact table.
> ⚠ Unclassified relations in agt_ws_gold: ['fact_sales']. These may be mart views or indicate naming convention issues (see ID 25).
> ⚠ 3 unclassified relation(s) — may indicate naming convention issues.
> ⚠ Inconsistent `dim_` prefix usage across dimension tables.

| Postgres Name | Model Filename | Alias Set | Classification |
|---------------|---------------|-----------|----------------|
| campaigns | g_dim_campaigns | ✓ | dim |
| customers | g_dim_customers | ✓ | dim |
| dates | g_dim_dates | ✓ | dim |
| dim_loyalty_cards | — | — | dim |
| fact_loyalty_card_events | — | — | unclassified |
| fact_sales | — | — | unclassified |
| loyalty_card_events | g_fct_loyalty_card_events | ✓ | unclassified |
| loyalty_card_program_effectiveness | q7 | ✓ | mart |
| loyalty_card_retention_analysis | q6 | ✓ | mart |
| loyalty_cards | g_dim_loyalty_cards | ✓ | dim |
| products | g_dim_products | ✓ | dim |
| sales | g_fct_sales | ✓ | fact |
| salespersons | g_dim_salespersons | ✓ | dim |
| stores | g_dim_stores | ✓ | dim |

## Passed Checks

- [ID 2] Duplicate fact rows
- [ID 4] Dimension grain incorrect
- [ID 5] Duplicate dimension rows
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
