
  create view "iLab"."agt_ws_n_silver"."customers__dbt_tmp"
    
    
  as (
    

with raw as (
    select * from "iLab"."agt_ws_n_bronze"."b_customers" 
),
cleaned as (
    select distinct
        customer_sk::INT as customer_sk,
        UPPER(customer_id::VARCHAR(16)) as customer_id, 
        TRIM(INITCAP(first_name::VARCHAR(32))) as first_name, 
        TRIM(INITCAP(last_name::VARCHAR(32))) as last_name, 
        TRIM(LOWER(email::TEXT)) as email, 
        TRIM(INITCAP(residential_location::VARCHAR(32))) as residential_location, 
        TRIM(INITCAP(customer_segment::VARCHAR(32))) as customer_segment,
        TRIM(customer_priority::VARCHAR(32)) as customer_priority,
        purchase_frequency::INTEGER as purchase_frequency
    from raw
    where customer_sk::TEXT ~ '^[0-9]+$' and customer_sk::int is not null-- Must be castable to an integer
    and TRIM(UPPER(customer_id))::TEXT ~ '^CUST\_[0-9]{5,6}$'
    and email::TEXT ~ '[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$'
    and TRIM(INITCAP(customer_segment)) IN ( -- Must be updated if new segments are ever introduced
        'First-time Buyer', 
        'Churn Risk', 
        'In-Store Regular', 
        'Occasional Shopper', 
        'Premium Shopper',
        'Budget Shopper', 
        'Deal Seeker', 
        'Loyal Customer', 
        'Online Shopper', 
        'High Value' 
    )
)
select * from cleaned 
order by customer_sk
  );