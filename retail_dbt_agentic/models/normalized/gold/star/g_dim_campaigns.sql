{{
    config(
        unique_key="campaign_sk", 
        alias="g_dim_campaigns" 
    )
}}

with campaigns as (
    select * from {{ ref("s_dim_campaigns") }}
)
select * from campaigns 