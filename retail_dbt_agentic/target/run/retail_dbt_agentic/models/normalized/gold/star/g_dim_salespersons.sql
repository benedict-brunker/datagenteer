
  
    

  create  table "iLab"."agt_ws_n_gold"."g_dim_salespersons__dbt_tmp"
  
  
    as
  
  (
    

with salespersons as (
    select * from "iLab"."agt_ws_n_silver"."salespersons"
) 
select * from salespersons
  );
  