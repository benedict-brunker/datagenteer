
  
    

  create  table "iLab"."agt_ws_n_bronze"."b_stores__dbt_tmp"
  
  
    as
  
  (
    

select
    store_sk,
    store_id,
    store_name,
    store_type,
    store_location,
    store_manager_sk
from "iLab"."agt_ws"."dim_stores"
  );
  