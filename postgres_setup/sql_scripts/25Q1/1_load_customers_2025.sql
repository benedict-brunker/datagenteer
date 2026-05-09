-- Load 2025 CRM customer re-export into normalized_staging.
-- The new export omits customer_sk (warehouse-generated) and customer_segment.
-- TRUNCATE reflects a full-table sync: the CRM sends its current state, replacing the prior load.
-- customer_sk and customer_segment will be NULL for all rows after this reload.

TRUNCATE normalized_staging.dim_customers;

COPY normalized_staging.dim_customers (customer_id, first_name, last_name, email, residential_location)
FROM '/data/2025/customers.csv'
DELIMITER ','
CSV HEADER;

SELECT count(*) AS loaded_customers FROM normalized_staging.dim_customers;
