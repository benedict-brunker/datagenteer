{{
    config(
        unique_key="campaign_sk", 
        alias="campaigns" 
    )
}}

with raw_campaigns as (
    select * from {{ ref("b_campaigns") }}
),
dates as (
    select date_sk from {{ ref("s_dim_dates") }}
), 
cleaned as (
    select 
        campaign_sk::INT as campaign_sk, 
        TRIM(UPPER(campaign_id::VARCHAR(8))) as campaign_id, 
        TRIM(INITCAP(campaign_name)) as campaign_name, 
        start_date_sk::INT as start_date_sk, 
        end_date_sk::INT as end_date_sk, 
        campaign_budget::NUMERIC(10,2) as campaign_budget
    from raw_campaigns r
    inner join dates sd -- Must be a key match for both the start and end dates in the dates dimension 
        on r.start_date_sk::INT = sd.date_sk 
    inner join dates ed 
        on r.end_date_sk::INT = ed.date_sk 
    where campaign_sk::TEXT ~ '^[0-9]+$' and campaign_sk::INT is not null 
    and campaign_id::TEXT ~ '^CAMP\_[0-9]{3}$'  
) 
SELECT * FROM cleaned 
ORDER BY campaign_sk
