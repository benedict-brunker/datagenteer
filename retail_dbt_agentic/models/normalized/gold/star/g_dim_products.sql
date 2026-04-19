{{
    config(
        unique_key="product_sk",
    )
}}

with products as (
    select * from {{ ref("s_dim_products") }}
)
select * from products