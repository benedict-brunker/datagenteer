-- Set-up script for denormalized table -- 

-- Create a denormalized schema 
create schema if not exists denormalized;

-- Create the primary table 
create table if not exists denormalized.bronze_sales (
-- All data types are cast to TEXT and are nullable to encourage ingestion: values to be cleaned later down the pipeline
	sales_sk TEXT null, 
	sales_id TEXT null, 
	customer_sk TEXT null, 
	product_sk TEXT null, 
	store_sk TEXT null, 
	salesperson_sk TEXT null, 
	campaign_sk TEXT null, 
	sales_date TEXT null, 
	total_amount TEXT null, 
	customer_segment TEXT null, 
	category TEXT null, 
	store_type TEXT null, 
	store_location TEXT null, 
	campaign_name TEXT null 
); 

-- Import csv data into table 
copy denormalized.bronze_sales 
from '/data/fact_sales_denormalized.csv'
delimiter ',' 
csv header; 

-- Verify data imported 
select * from denormalized.bronze_sales limit 10; 
	