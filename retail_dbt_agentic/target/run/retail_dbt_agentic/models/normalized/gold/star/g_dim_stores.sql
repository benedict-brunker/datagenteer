
  
    

  create  table "iLab"."agt_ws_n_gold"."g_dim_stores__dbt_tmp"
  
  
    as
  
  (
    

with stores as (
    select * from "iLab"."agt_ws_n_silver"."stores"
)
select * from stores
  );
  