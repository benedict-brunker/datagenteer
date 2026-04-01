
  
    

  create  table "iLab"."agt_ws_n_gold"."g_dim_dates__dbt_tmp"
  
  
    as
  
  (
    

with dates as (
    select * from "iLab"."agt_ws_n_silver"."dates"
)
select * from dates
  );
  