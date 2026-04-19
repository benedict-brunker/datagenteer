{{
    config(
        unique_key="sales_sk",
        alias="sales_denormalized"
    )
}}

select 
    sales_sk, 
    sales_id, 
    customer_sk, 
    product_sk,
    store_sk,
    salesperson_sk,
    campaign_sk,
    sales_date,
    total_amount,
    customer_segment,
    category,
    store_type,
    store_location,
    campaign_name 
from {{ source('raw_denormalized', 'raw_sales')}}