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
FROM '/data/2025/sales.csv'
DELIMITER ','
CSV HEADER;

SELECT count(*) AS loaded_sales FROM normalized_staging.fact_sales_2025;
