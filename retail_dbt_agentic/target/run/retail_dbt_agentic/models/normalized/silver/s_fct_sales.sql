
  create view "iLab"."agt_ws_n_silver"."s_fct_sales__dbt_tmp"
    
    
  as (
    

with raw_sales as (
    select * from "iLab"."agt_ws_n_bronze"."b_sales_norm"
),
customers as (
    select * from "iLab"."agt_ws_n_silver"."customers"
),
products as (
    select * from "iLab"."agt_ws_n_silver"."products"
),
stores as (
    select * from "iLab"."agt_ws_n_silver"."stores"
),
salespersons as (
    select * from "iLab"."agt_ws_n_silver"."salespersons"
),
campaigns as (
    select * from "iLab"."agt_ws_n_silver"."campaigns"
),
cleaned as (
    select 
        sales_sk::BIGINT as sales_sk, 
        TRIM(UPPER(sales_id::VARCHAR(16))) as sales_id,
        customer_sk::INT as customer_sk, 
        product_sk::INT as product_sk, 
        store_sk::INT as store_sk, 
        salesperson_sk::INT as salesperson_sk, 
        campaign_sk::INT as campaign_sk, 
        sales_date::TIMESTAMP as sales_datetime, -- renamed for greater clarity 
        -- Currently assumes that no single sale will be greater than $9,999.99
        -- At present the highest single sale was for $4,999.98 
        total_amount::NUMERIC(6,2) as total_amount 
    from raw_sales 
    where sales_sk::TEXT ~ '^[0-9]+$'  -- fixed: cast to TEXT before regex match; ~ operator requires text type
    and sales_id::TEXT ~ '^SALES\_[0-9]{7}$' -- Will need to be changed if 1B sales is reached
    and sales_date::TEXT ~ '^[12][90][0-9]{2}-[01][0-9]-[0-3][0-9] [0-2][0-9]:[0-5][0-9]:[0-5][0-9]'  -- fixed: cast to TEXT before regex match
    and total_amount::TEXT ~ '^[0-9]{1,4}\.[0-9]{1,2}$'  -- fixed: cast to TEXT before regex match
),
merged as (
    -- JOIN on foreign keys to ensure dimensional key matches 
    select 
        cln.*
    from cleaned cln
    inner join customers cst 
        on cln.customer_sk = cst.customer_sk 
    inner join products prd 
        on cln.product_sk = prd.product_sk 
    inner join stores str 
        on cln.store_sk = str.store_sk 
    inner join salespersons sps 
        on cln.salesperson_sk = sps.salesperson_sk 
    inner join campaigns cmp 
        on cln.campaign_sk = cmp.campaign_sk 
)
SELECT * 
FROM merged 
ORDER BY sales_sk
  );