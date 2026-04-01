
  
    

  create  table "iLab"."agt_ws_n_bronze"."b_sales_norm__dbt_tmp"
  
  
    as
  
  (
    

select
    sales_sk, 
    sales_id,
    customer_sk,
    product_sk,
    store_sk,
    salesperson_sk,
    campaign_sk,
    sales_date,
    total_amount
from "iLab"."agt_ws"."fact_sales_normalized"
  );
  