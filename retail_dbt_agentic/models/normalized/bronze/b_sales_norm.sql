{{
    config(
        unique_key="sales_sk",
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
    total_amount
from {{ source('raw_normalized', 'raw_sales')}}