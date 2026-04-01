{{
    config(
        unique_key="date_sk", 
    )
}}

with dates as (
    select * from {{ ref("s_dim_dates") }}
)
select * from dates 