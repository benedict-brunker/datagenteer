
  create view "iLab"."agt_ws_n_silver"."products__dbt_tmp"
    
    
  as (
    

with raw as (
    select * from "iLab"."agt_ws_n_bronze"."b_products"
),
cleaned as (
    select 
        product_sk::INT as product_sk, 
        TRIM(UPPER(product_id::VARCHAR(16))) as product_id, 
        TRIM(product_name::TEXT) as product_name, -- no length constraint 
        TRIM(INITCAP(category::VARCHAR(32))) as category, 
        TRIM(brand::TEXT) as brand,  -- no length constraint
        TRIM(INITCAP(origin_location::TEXT)) as origin_location 
    from raw 
    where product_sk::TEXT ~ '^[0-9]+$' and product_sk::int is not null
    and TRIM(UPPER(product_id))::TEXT ~ '^PROD\_[0-9]{5}$'
) 
select * from cleaned
order by product_sk  -- ✦ moved ORDER BY from inside CTE to final SELECT (invalid in PostgreSQL inside CTEs)
  );