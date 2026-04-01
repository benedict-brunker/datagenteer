
  
    

  create  table "iLab"."agt_ws_n_gold"."g_dim_campaigns__dbt_tmp"
  
  
    as
  
  (
    

with campaigns as (
    select * from "iLab"."agt_ws_n_silver"."campaigns"
)
select * from campaigns
  );
  