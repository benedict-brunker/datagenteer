
  
    

  create  table "iLab"."agt_ws_n_gold"."g_dim_customers__dbt_tmp"
  
  
    as
  
  (
    

SELECT
    customer_sk::INTEGER,
    customer_id,
    first_name,
    last_name,
    email,
    residential_location,
    customer_segment,
    customer_priority,
    purchase_frequency
FROM "iLab"."agt_ws_n_silver"."customers"
  );
  