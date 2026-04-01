
  
    

  create  table "iLab"."agt_ws_n_bronze"."b_dates__dbt_tmp"
  
  
    as
  
  (
    

select
    "full_date",
    "date_sk",
    "year",
    "month",
    "day", 
    "weekday", 
    "quarter" 
from "iLab"."agt_ws"."dim_dates"
  );
  