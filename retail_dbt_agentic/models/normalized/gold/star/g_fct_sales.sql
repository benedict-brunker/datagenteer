{{
    config(
        unique_key="sales_sk", 
    )
}}

with sales as (
    select * from {{ ref("s_fct_sales") }}
)
select * from sales