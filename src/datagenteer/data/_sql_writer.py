"""Generate SQL loading scripts for 2025 source data into normalized_staging."""
from pathlib import Path


def write(sql_dir: Path, data_container_prefix: str = "/data/2025") -> None:
    """Write three SQL scripts to sql_dir.

    The data_container_prefix is the path as seen inside the postgres container
    (docker-compose mounts <repo_root>/data → /data, so 2025 files are at /data/2025/).
    """
    sql_dir.mkdir(parents=True, exist_ok=True)

    _write_customers(sql_dir, data_container_prefix)
    _write_campaigns(sql_dir, data_container_prefix)
    _write_sales(sql_dir, data_container_prefix)
    print(f"  SQL scripts written to {sql_dir}/")


def _write_customers(sql_dir: Path, prefix: str) -> None:
    # The 2025 CRM export omits customer_sk and customer_segment.
    # TRUNCATE + reload reflects a "full table sync" from the CRM (current snapshot replaces prior).
    # customer_sk and customer_segment columns will be NULL after this load.
    content = f"""\
-- Load 2025 CRM customer re-export into normalized_staging.
-- The new export omits customer_sk (warehouse-generated) and customer_segment.
-- TRUNCATE reflects a full-table sync: the CRM sends its current state, replacing the prior load.
-- customer_sk and customer_segment will be NULL for all rows after this reload.

TRUNCATE normalized_staging.dim_customers;

COPY normalized_staging.dim_customers (customer_id, first_name, last_name, email, residential_location)
FROM '{prefix}/customers.csv'
DELIMITER ','
CSV HEADER;

SELECT count(*) AS loaded_customers FROM normalized_staging.dim_customers;
"""
    (sql_dir / "1_load_customers_2025.sql").write_text(content)


def _write_campaigns(sql_dir: Path, prefix: str) -> None:
    # 2025 campaigns are entirely new (no CAMP_001–050 overlap).
    # New schema: start_date / end_date as ISO dates rather than date_sk foreign keys.
    # end_date may be NULL (campaign still active at CRM export time).
    # A separate staging table avoids polluting the 2024 dim_campaigns schema.
    content = f"""\
-- Load 2025 campaigns into a dedicated staging table.
-- Schema differs from 2024: start_date / end_date are ISO dates, not date_sk references.
-- end_date is nullable — blank values in the CSV represent campaigns still active at export time.

CREATE TABLE IF NOT EXISTS normalized_staging.dim_campaigns_2025 (
    campaign_id      TEXT,
    campaign_name    TEXT,
    start_date       TEXT,
    end_date         TEXT,   -- NULL when campaign has not yet ended
    campaign_budget  TEXT
);

TRUNCATE normalized_staging.dim_campaigns_2025;

COPY normalized_staging.dim_campaigns_2025
FROM '{prefix}/campaigns.csv'
DELIMITER ','
CSV HEADER;

SELECT count(*) AS loaded_campaigns FROM normalized_staging.dim_campaigns_2025;
"""
    (sql_dir / "2_load_campaigns_2025.sql").write_text(content)


def _write_sales(sql_dir: Path, prefix: str) -> None:
    # 2025 fact rows use natural dimension keys (customer_id, product_id, etc.) rather than _sk.
    # This reflects a modern CRM/ERP export that carries business identifiers, not warehouse surrogates.
    # A separate staging table avoids schema conflicts with the existing fact_sales table.
    content = f"""\
-- Load Q1 2025 sales facts into a dedicated staging table.
-- Uses natural dimension keys (customer_id, product_id, etc.) rather than _sk surrogates.
-- The warehouse pipeline is responsible for resolving natural keys → surrogate keys.

CREATE TABLE IF NOT EXISTS normalized_staging.fact_sales_2025 (
    sales_id        TEXT,
    customer_id     TEXT,
    product_id      TEXT,
    store_id        TEXT,
    salesperson_id  TEXT,
    campaign_id     TEXT,
    sales_date      TEXT,
    total_amount    TEXT
);

COPY normalized_staging.fact_sales_2025
FROM '{prefix}/sales.csv'
DELIMITER ','
CSV HEADER;

SELECT count(*) AS loaded_sales FROM normalized_staging.fact_sales_2025;
"""
    (sql_dir / "3_load_sales_2025.sql").write_text(content)
