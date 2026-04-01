
  
    

  create  table "iLab"."agt_ws_n_bronze"."b_salespersons__dbt_tmp"
  
  
    as
  
  (
    

select
    salesperson_sk,
    salesperson_id,
    salesperson_name,
    salesperson_role
from "iLab"."agt_ws"."dim_salespersons"
  );
  