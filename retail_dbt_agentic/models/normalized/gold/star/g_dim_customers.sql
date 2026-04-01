{{ config(materialized='table') }}

SELECT
    customer_sk::INTEGER,
    customer_id,
    first_name,
    last_name,
    email,
    residential_location,
    customer_segment,
    customer_priority,
    purchase_frequency
FROM {{ ref('s_dim_customers') }}