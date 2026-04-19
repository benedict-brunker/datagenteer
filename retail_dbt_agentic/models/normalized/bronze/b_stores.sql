{{
    config(
        unique_key="store_sk",
    )
}}

select
    store_sk,
    store_id,
    store_name,
    store_type,
    store_location,
    store_manager_sk
from {{ source('raw_normalized', 'raw_stores')}}