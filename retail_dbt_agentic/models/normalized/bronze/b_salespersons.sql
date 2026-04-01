{{
    config(
        unique_key="salesperson_sk",
    )
}}

select
    salesperson_sk,
    salesperson_id,
    salesperson_name,
    salesperson_role
from {{ source('raw_normalized', 'raw_salespersons')}}