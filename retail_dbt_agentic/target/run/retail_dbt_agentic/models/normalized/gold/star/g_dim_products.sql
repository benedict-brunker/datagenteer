
  
    

  create  table "iLab"."agt_ws_n_gold"."g_dim_products__dbt_tmp"
  
  
    as
  
  (
    

with products as (
    select * from "iLab"."agt_ws_n_silver"."products"
)
select * from products
  );
  