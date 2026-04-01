{{
    config(
        unique_key="salesperson_sk", 
    )
}}

with salespersons as (
    select * from {{ ref("s_dim_salespersons") }}
) 
select * from salespersons