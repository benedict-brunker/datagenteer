

select 
    campaign_sk, 
    campaign_id, 
    campaign_name,
    start_date_sk,
    end_date_sk,
    campaign_budget 
from "iLab"."agt_ws"."dim_campaigns"