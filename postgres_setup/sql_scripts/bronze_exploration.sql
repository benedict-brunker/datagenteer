-- Non-functional SQL queries, not needed for database setup 
-- These queries are for determining proper datatypes and constraints in setup_normalized_star.sql 

-- Dates 
select * from normalized_staging.dim_dates limit 5;

select 
	MIN(TO_DATE(full_date, 'YYYY-MM-DD')) as earliest_date, 
	MAX(TO_DATE(full_date, 'YYYY-MM-DD')) as latest_date
from normalized_staging.dim_dates;
-- All dates over 2024 

select 
	MIN(date_sk::INT) as date_sk_lowest, 
	MAX(date_sk::INT) as date_sk_highest
from normalized_staging.dim_dates; 
-- 1-366 

select distinct year from normalized_staging.dim_dates;  
-- only 2024 

select distinct month::int from normalized_staging.dim_dates order by month;  
-- 1-12 

select distinct day::int from normalized_staging.dim_dates order by day; 
-- day of month: 1-31 

select distinct weekday::int from normalized_staging.dim_dates order by weekday;  
-- 1-7 

select distinct quarter::int from normalized_staging.dim_dates order by quarter; 
-- 1-4 


-- Products 
select * from normalized_staging.dim_products limit 5; 

-- check uniqueness of product_sk 
select 
	COUNT(distinct product_sk) as n_unique_product_sk, 
	COUNT(*) as n_rows 
from normalized_staging.dim_products; 

-- check character lengths of product_id 
select 
	MIN(LENGTH(product_id)) as shortest_product_id_length, 
	MAX(LENGTH(product_id)) as longest_product_id_length
from normalized_staging.dim_products;

-- Unique categories 
select distinct category from normalized_staging.dim_products; 

select 
	MIN(LENGTH(category)) as shortest_category_length, 
	MAX(LENGTH(category)) as longest_category_length
from normalized_staging.dim_products; 

select distinct brand from normalized_staging.dim_products; 
	
select distinct origin_location from normalized_staging.dim_products; 

-- Campaigns 
select * from normalized_staging.dim_campaigns limit 10; 

select 
	MIN(LENGTH(campaign_id)) as shortest_campaign_id, 
	MAX(LENGTH(campaign_id)) as longest_campaign_id 
from normalized_staging.dim_campaigns; 
-- 8 for both 

select 
	MIN(SPLIT_PART(campaign_id, '_', 2)::INT) as CID_lower, 
	MAX(SPLIT_PART(campaign_id, '_', 2)::INT) as CID_upper
from normalized_staging.dim_campaigns;
-- There have been 50 campaigns over 2024 

select 
	MIN(campaign_budget::BIGINT) as min_budget, 
	MAX(campaign_budget::BIGINT) as max_budget 
from normalized_staging.dim_campaigns 
where campaign_budget ~ '^[0-9]+$';
-- 105,815 to 987,420 

select campaign_budget 
from normalized_staging.dim_campaigns 
where campaign_budget like '%.%'; 
-- currently no decimals

-- Customers 
select * from normalized_staging.dim_customers limit 10; 

select 
	MIN(LENGTH(customer_id)) as shortest_customer_id, 
	MAX(LENGTH(customer_id)) as longest_customer_id 
from normalized_staging.dim_customers; 
-- 10-11, interesting: 

select customer_id from normalized_staging.dim_customers 
where LENGTH(customer_id) > 10; 
-- one customer_id of length 11: "CUST_100000"

select COUNT(distinct customer_id) as n_CIDs from normalized_staging.dim_customers; 
-- 100,000 distinct customer_id in table 

select COUNT(*) as n_rows from normalized_staging.dim_customers; 
-- over 100,000 rows 

select distinct customer_segment from normalized_staging.dim_customers; 

select 
	distinct SPLIT_PART(email, '@', 2) as email_domain 
from normalized_staging.dim_customers; 
	

-- Salespersons 
select * from normalized_staging.dim_salespersons limit 10; 

select 
	min(length(salesperson_id)) as shortest_sid_length, 
	max(length(salesperson_id)) as longest_sid_length 
from normalized_staging.dim_salespersons; 
-- 7 min and max 

select 
	min(split_part(salesperson_id, 'P', 2)::int) as lowest_SID, 
	max(split_part(salesperson_id, 'P', 2)::int) as highest_SID 
from normalized_staging.dim_salespersons; 

select salesperson_id from normalized_staging.dim_salespersons 
where split_part(salesperson_id, 'P', 2)::int = 2000; 

select distinct salesperson_role from normalized_staging.dim_salespersons; 

-- Stores 
select * from normalized_staging.dim_stores limit 10; 

select
	min(length(store_id)) as shortest_store_id, 
	max(length(store_id)) as longest_store_id 
from normalized_staging.dim_stores; 

select 
	min(split_part(store_id, '_', 2)::int) as lowest_sid, 
	max(split_part(store_id, '_', 2)::int) as highest_sid 
from normalized_staging.dim_stores; 

select distinct store_name from normalized_staging.dim_stores; 
-- currently 50 unique store_name

select distinct store_type from normalized_staging.dim_stores; 
-- currently only 3 distinct store types 

-- Facts 
select * from normalized_staging.facts_sales limit 10; 

select 
	min(sales_sk::int) as sales_sk_lowest, 
	max(sales_sk::int) as sales_sk_highest 
from normalized_staging.facts_sales; 
-- 1M sales in one year 

select 
	min(total_amount::numeric) as lowest_sale_amount, 
	max(total_amount::numeric) as highest_sale_amount 
from normalized_staging.facts_sales; 
-- highest sale: 4,999.98 
-- so precision of 6 needed at minimum 


select 
	min(length(sales_id)) as 