
  create view "iLab"."agt_ws_n_silver"."dates__dbt_tmp"
    
    
  as (
    

with raw as ( -- dates already in the bronze dim table 
    select * from "iLab"."agt_ws_n_bronze"."b_dates"
),
cleaned as (
    select distinct
        full_date::DATE as full_date,
        date_sk::BIGINT as date_sk, 
        "year"::INT as "year", 
        "month"::SMALLINT as "month",
        "day"::SMALLINT as "day_of_month",  -- rename to be clearer
        "weekday"::SMALLINT as "weekday", 
        "quarter"::SMALLINT as "quarter" 
    FROM raw
    WHERE full_date::TEXT ~ '^[12][0-9]{3}-[01][0-9]-[0-3][0-9]$' and full_date::date is not null
    AND date_sk::TEXT ~ '^[0-9]+$' and date_sk::INT is not null 
    AND "month"::int BETWEEN 1 AND 12
    AND "day"::int BETWEEN 1 AND 31 
    AND "weekday"::int BETWEEN 1 AND 7 
    AND "quarter"::int BETWEEN 1 AND 4 
    ORDER BY full_date 
)
select * from cleaned
  );