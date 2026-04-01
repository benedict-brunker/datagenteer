
  create view "iLab"."agt_ws_n_silver"."stores__dbt_tmp"
    
    
  as (
     

with raw_stores as (
    select * from "iLab"."agt_ws_n_bronze"."b_stores"
),
store_managers as (
    select 
        salesperson_sk 
    FROM "iLab"."agt_ws_n_silver"."salespersons" 
),
merged as ( 
    select 
        store_sk::INT as store_sk, 
        TRIM(UPPER(store_id::VARCHAR(16))) as store_id,  
        TRIM(store_name)::TEXT as store_name, 
        TRIM(INITCAP(store_type::VARCHAR(32))) as store_type, 
        TRIM(INITCAP(store_location::VARCHAR(32))) as store_location, 
        store_manager_sk::INT as store_manager_sk 
    from raw_stores r
    inner join store_managers s  -- There must be a key match in the salespersons table for the record to be considered valid
        on r.store_manager_sk::INT = s.salesperson_sk 
    where store_sk::TEXT ~ '^[0-9]+$' and store_sk::INT is not null  -- ✦ fixed: cast to TEXT before regex match; ~ operator requires text type
    and UPPER(store_id)::TEXT ~ 'STR\_[0-9]{5}$'
) 
select * from merged
order by store_sk
  );