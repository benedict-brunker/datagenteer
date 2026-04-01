
  
    

  create  table "iLab"."agt_ws_n_gold"."g_fct_sales__dbt_tmp"
  
  
    as
  
  (
    

with sales as (
    select * from "iLab"."agt_ws_n_silver"."s_fct_sales"
)
select * from sales
  );
  