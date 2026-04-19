{{
    config(
        unique_key="store_sk", 
    )
}}

with stores as (
    select * from {{ ref("s_dim_stores") }}
)
select * from stores 