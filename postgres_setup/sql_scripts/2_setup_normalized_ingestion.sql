-- Script for setting up normalized schema 

drop schema if exists normalized_staging cascade; 

-- Create the normalized bronze schema 
create schema if not exists normalized_staging; 
-- Note: even though data is already normalized, a bronze ingestion layer is still necessary because some data formats are not postgres friendly (dates e.g.) 


-- BRONZE Table Shells 

-- Date Dimension 
create table if not exists normalized_staging.dim_dates (
	full_date TEXT null, 
	date_sk TEXT null, 
	year TEXT null, 
	month TEXT null, 
	day TEXT null, 
	weekday TEXT null, 
	quarter TEXT null 
	); 

-- Products Dimension 
create table if not exists normalized_staging.dim_products ( 
	product_sk TEXT null, 
	product_id TEXT null, 
	product_name TEXT null, 
	category TEXT null, 
	brand TEXT null, 
	origin_location TEXT null 
); 

-- Campaigns Dimension 
create table if not exists normalized_staging.dim_campaigns ( 
	campaign_sk TEXT null, 
	campaign_id TEXT null, 
	campaign_name TEXT null, 
	start_date_sk TEXT null, 
	end_date_sk TEXT null, 
	campaign_budget TEXT null 
	); 

-- Customers Dimension 
create table if not exists normalized_staging.dim_customers (
	customer_sk TEXT null, 
	customer_id TEXT null, 
	first_name TEXT null, 
	last_name TEXT null, 
	email TEXT null, 
	residential_location TEXT null, 
	customer_segment TEXT null 
	); 

-- Salespersons Dimension
create table if not exists normalized_staging.dim_salespersons (
	salesperson_sk TEXT null,
	salesperson_id TEXT null,
	salesperson_name TEXT null,
	salesperson_role TEXT null,
	store_sk TEXT null
	);

-- Stores Dimension 
create table if not exists normalized_staging.dim_stores (
	store_sk TEXT null, 
	store_id TEXT null, 
	store_name TEXT null, 
	store_type TEXT null, 
	store_location TEXT null, 
	store_manager_sk TEXT null 
	); 

-- FACTS table 
create table if not exists normalized_staging.fact_sales (
	sales_sk TEXT null, 
	sales_id TEXT null, 
	customer_sk TEXT null, 
	product_sk TEXT null, 
	store_sk TEXT null, 
	salesperson_sk TEXT null, 
	campaign_sk TEXT null, 
	sales_date TEXT null, 
	total_amount TEXT null 
	); 

-- DATA LOADING 

-- Dates 
copy normalized_staging.dim_dates 
from '/data/dim_dates.csv'
delimiter ',' 
csv header; 

select * from normalized_staging.dim_dates limit 5;

-- Products 
copy normalized_staging.dim_products 
from '/data/dim_products.csv' 
delimiter ',' 
csv header; 

select * from normalized_staging.dim_products limit 5; 

-- Campaigns 
copy normalized_staging.dim_campaigns 
from '/data/dim_campaigns.csv' 
delimiter ',' 
csv header; 

select * from normalized_staging.dim_campaigns limit 5; 

-- Customers 
copy normalized_staging.dim_customers 
from '/data/dim_customers.csv' 
delimiter ',' 
csv header;  

select * from normalized_staging.dim_customers limit 5; 

-- Salespersons 
copy normalized_staging.dim_salespersons
from '/data/dim_salespersons_cleaned.csv'
delimiter ','
csv header;

select * from normalized_staging.dim_salespersons limit 5;  

-- Stores 
copy normalized_staging.dim_stores 
from '/data/dim_stores.csv' 
delimiter ',' 
csv header;  

select * from normalized_staging.dim_stores limit 5;  

-- Facts 
copy normalized_staging.fact_sales 
from '/data/fact_sales_normalized.csv' 
delimiter ',' 
csv header;  

select * from normalized_staging.fact_sales limit 5;  




