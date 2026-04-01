
  
    

  create  table "iLab"."agt_ws_n_bronze"."b_products__dbt_tmp"
  
  
    as
  
  (
    

select
    product_sk,
    product_id,
    product_name,
    category,
    brand,
    origin_location
from "iLab"."agt_ws"."dim_products"
  );
  