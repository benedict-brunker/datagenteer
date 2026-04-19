{{
    config(
        unique_key="date_sk",
    )
}}

select
    "full_date",
    "date_sk",
    "year",
    "month",
    "day", 
    "weekday", 
    "quarter" 
from {{ source('raw_normalized', 'raw_dates')}}