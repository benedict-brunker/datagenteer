{{
    config(
        unique_key="customer_sk",
    )
}}

select
    customer_sk,
    customer_id,
    first_name,
    last_name,
    email,
    residential_location,
    customer_segment,
    customer_priority,
    purchase_frequency
from {{ source('raw_normalized', 'raw_customers')}}