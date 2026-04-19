{{
    config(
        unique_key="campaign_sk",
        alias='b_campaigns'
    )
}}

select 
    campaign_sk, 
    campaign_id, 
    campaign_name,
    start_date_sk,
    end_date_sk,
    campaign_budget 
from {{ source('raw_normalized', 'raw_campaigns')}}