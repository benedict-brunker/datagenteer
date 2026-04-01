
  create view "iLab"."agt_ws_n_silver"."salespersons__dbt_tmp"
    
    
  as (
     

with raw as (
    select * from "iLab"."agt_ws_n_bronze"."b_salespersons"
),
cleaned as (
    select 
        salesperson_sk::INT as salesperson_sk, 
        TRIM(UPPER(salesperson_id::VARCHAR(8))) as salesperson_id, 
        TRIM(INITCAP(salesperson_name::VARCHAR(32))) as salesperson_name, 
        TRIM(INITCAP(salesperson_role::VARCHAR(32))) as salesperson_role 
    FROM raw 
    WHERE salesperson_sk::TEXT ~ '^[0-9]+$' AND salesperson_sk::INT IS NOT NULL
    AND salesperson_id::TEXT ~ '^SP[0-9]{5}$'
    AND TRIM(salesperson_name)::TEXT ~ '^[^\d!@#$%^&*()_+=[\]{}<>?/\\|]{2,32}'
    AND TRIM(INITCAP(salesperson_role)) IN (
        'Salesperson', 
        'Manager', 
        'Sales Associate', 
        'Senior Salesperson' 
    )
) 
SELECT * FROM cleaned
ORDER BY salesperson_sk
  );