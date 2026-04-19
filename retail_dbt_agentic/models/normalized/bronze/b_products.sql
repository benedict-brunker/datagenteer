{{
    config(
        unique_key="product_sk",
    )
}}

select
    product_sk,
    product_id,
    product_name,
    category,
    brand,
    origin_location
from {{ source('raw_normalized', 'raw_products')}}