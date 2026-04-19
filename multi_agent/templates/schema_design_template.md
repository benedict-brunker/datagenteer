# Schema Design Document

> This document describes the design decisions for this data warehouse.
> The Architect Agent reads this document to understand project-specific
> conventions before making schema evolution decisions.
> 
> Edit this file to reflect your actual project. Save it as
> `docs/schema_design.md` in your dbt project root.

## Architecture Overview

### Layer Structure
- **Bronze (agt_ws_n_bronze / b_*)**: Raw data ingestion, minimal transformation. 
  Source tables are read via `{{ source() }}`. No business logic.
- **Silver (agt_ws_n_silver / s_*)**: Cleaned, typed, deduplicated. 
  Implements SCD logic. References bronze models via `{{ ref() }}`.
- **Gold (agt_ws_n_gold / g_*)**: Business-ready star schema.
  Dimension and fact tables for reporting. References silver models.

### Source Tables
- Schema: `agt_ws` (raw data layer — the ONLY schema where ALTER TABLE is permitted)
- Tables: customers, products, sales, dates

## Star Schema Design

### Dimension Tables
| Table | Type | SCD Strategy | Key Column | Notes |
|-------|------|-------------|------------|-------|
| dim_customers | Dimension | Type 1 (overwrite) | customer_id | |
| dim_products | Dimension | Type 1 (overwrite) | product_id | |
| dim_dates | Dimension | Static | date_id | Pre-populated calendar |

### Fact Tables
| Table | Grain | Measures | Foreign Keys |
|-------|-------|----------|-------------|
| fct_sales | One row per transaction | quantity, total_amount, discount | customer_id, product_id, date_id |

## Naming Conventions
- Bronze models: `b_<entity>` (e.g., `b_customers`)
- Silver models: `s_dim_<entity>` or `s_fct_<entity>`
- Gold models: `g_dim_<entity>` or `g_fct_<entity>`
- Source prefix in SQL: always schema-qualified (e.g., `agt_ws.customers`)

## SCD Policies
- **Default**: Type 1 (overwrite) unless specified otherwise
- **When to use Type 2**: When business requires historical tracking of attribute changes
  (e.g., customer tier changes, product category reclassification)
- **Type 2 implementation**: Add `valid_from`, `valid_to`, `is_current` columns in silver layer

## Known Issues & Conventions
- `s_fct_sales.sql` uses `alias="sales"` which can collide at gold layer
- dbt_project.yml model block uses key `retail_db_agentic` (missing 'tic')
- Always use `+model_name` for upstream deps, `model_name+` for downstream in dbt selectors

## Change Log
| Date | Change | Models Affected |
|------|--------|----------------|
| (Add entries as schema evolves) | | |
