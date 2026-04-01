
  
    

  create  table "iLab"."agt_ws_d_bronze"."sales_denormalized__dbt_tmp"
  
  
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
    total_amount,
    customer_segment,
    category,
    store_type,
    store_location,
    campaign_name 
from "iLab"."agt_ws"."fact_sales_denormalized"
  );
  