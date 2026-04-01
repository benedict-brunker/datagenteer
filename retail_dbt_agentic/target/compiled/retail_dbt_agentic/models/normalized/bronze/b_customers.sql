

select
    customer_sk,
    customer_id,
    first_name,
    last_name,
    email,
    residential_location,
    customer_segment,
    customer_priority,
    purchase_frequency
from "iLab"."agt_ws"."dim_customers"