-- Star Schema Creation 

-- Create the star schema 
create schema if not exists normalized_star;  

-- STAR Table Shells 

-- Date Dimension 
create table if not exists normalized_star.dim_dates (
	full_date DATE unique not NULL, 
	date_sk INTEGER primary key, 
	year smallint not NULL,  -- Assuming this database won't persist beyond the year 32,000 AD 
	month smallint not NULL,
	day smallint not NULL, 
	weekday smallint not NULL, 
	quarter smallint not null  
); 

-- Products 
create table if not exists normalized_star.dim_products ( 
	product_sk INTEGER primary key, 
	product_id VARCHAR(10) unique not null, -- product_id should be 10 chars in current model, i.e. "PROD_xxxxx", e.g. "PROD_00001"
	product_name TEXT, 	-- no length constraint 
	category TEXT, 		-- length constraint probably unnecessary here
	brand TEXT, 
	origin_location TEXT 
); 

-- Campaigns 
create table if not exists normalized_star.dim_campaigns (

	campaign_sk INTEGER primary key, 
	
	-- all campaign_id currently have 8 characters 
	-- permitting up to 15 here to allow some flexibility for growth and refactoring while maintaining some memory efficiency
	campaign_id VARCHAR(15) unique not null, 
	
	campaign_name TEXT, 
	
	start_date_sk INTEGER,
	constraint fk_campaign_start_date 
		foreign key (start_date_sk) 
		references normalized_star.dim_dates(date_sk),
		
	end_date_sk INTEGER, 
	constraint fk_campaign_end_date 
		foreign key (end_date_sk) 
		references normalized_star.dim_dates(date_sk), 
		
	campaign_budget INTEGER 
	-- Assumes: 
	--	No campaign will have a budget over 2.1B
	-- 	Reporting will continue to be in whole numbers (float values added will be rounded automatically) 
	
); 

-- Customers 
create table if not exists normalized_star.dim_customers (

	customer_sk INTEGER primary key, 
	
	-- Extremely unlikely we will ever need more characters than 15 (current max is 11 for the 100,000th customer) 
	-- Allowing 15 mostly for memory efficiency with some flexibility 
	customer_id VARCHAR(15) unique not null, 
	
	-- Initcap formats, e.g. first_name:"Chelsey", last_name:"Francis" 
	first_name TEXT,  
	last_name TEXT, 
	
	email TEXT, -- add a formatting constraint later 
	
	residential_location TEXT, -- Initcap 
	
	customer_segment TEXT -- Initcap, limited allowable values 

); 

-- Salespersons 
create table if not exists normalized_star.dim_salespersons (
	
	salesperson_sk INTEGER primary key, 
	
	salesperson_id VARCHAR(8) unique not null, 
	-- All values in original table have 7 characters formatted as "SPXXXXX", e.g. "SP00001"
	-- lowest value is "SP00001" and highest is "SP02000"
	-- so VARCHAR(8) allows IDs formatted this way to grow to "SP99999" 
	-- However, note that the formatting is different to other business IDs in dimensions: 
	-- The others are formatted as "<entity_code>_XXXXX" (i.e. with _ separating entity code from number) 
	-- so VARCHAR(8) also allows refactoring the ID for consistency to "SP_XXXXX" 
	-- But that refactoring limits ID growth to "SP_99999"
	-- So this constraint may have to be altered if: 
	--		IDs refactored for consistency 
	-- 		AND more than 9,999 unique salespersons come to be employed 
	
	salesperson_name TEXT,
	-- Note: formatting is inconsistent with dim_customers, which separates first_name and last_name fields
	-- 		Would a fully normalized (3NF silver) schema just have its own "people" dimension?
	-- 		E.g. if "John Norris" were both a salesperson and a customer ...
	-- 			Should he have an entry in dim_people, linked to IDs in both dim_salespersons and dim_customers?

	salesperson_role TEXT,
	-- Note: 3NF might have a separate table for this dimension?
	-- 	Because e.g. what if we want to add attributes that are role-specific rather than salesperson specific?

	store_sk TEXT
	-- Home store for this salesperson; agents should cast to INTEGER and add FK constraint downstream
);
-- Note: this table seems to refer only to employees who directly transact sales 
-- 	So if the data were to grow to include employees more broadly, it might have to be refactored or at least renamed to dim_employees e.g. 


-- Stores 
create table if not exists normalized_star.dim_stores (
	store_sk INTEGER primary key, 
	
	-- all current IDs have only 9 characters 
	-- allowing 15 here largely for memory efficiency while permitting growth or refactoring
	store_id varchar(15) unique not null, 
	
	store_name TEXT, 
	
	-- Note: for a silver layer you might decompose store_type into its own dim table 
	-- 	But this is only practically needed if you had distinct attributes for store_type
	-- 	Currently there are only 3 unique store_type values 
	store_type TEXT,  
	
	-- For 3NF you might have a separate locations dimension that this is linked to 
	store_location TEXT, 
	
	store_manager_sk INTEGER, 
	constraint fk_store_manager_sk 
		foreign key (store_manager_sk)
		references normalized_star.dim_salespersons(salesperson_sk)
); 

-- Facts 
create table if not exists normalized_star.fact_sales (

	-- BIGINT probably unnecessary but defensive because transaction records could grow very fast
	sales_sk BIGINT primary key, 
	
	-- no char-length constraint on sales_id because not an SCD and may grow very fast 
	sales_id text unique,  
	
	customer_sk INTEGER, 
	constraint fk_fct_customers 
		foreign key (customer_sk) 
		references normalized_star.dim_customers(customer_sk), 
		
	product_sk INTEGER, 
	constraint fk_fct_products 
		foreign key (product_sk) 
		references normalized_star.dim_products(product_sk), 
	
	store_sk INTEGER, 
	constraint fk_fct_stores 
		foreign key (store_sk) 
		references normalized_star.dim_stores(store_sk), 
		
	salesperson_sk INTEGER, 
	constraint fk_fct_salespersons 
		foreign key (salesperson_sk) 
		references normalized_star.dim_salespersons(salesperson_sk), 
	
	campaign_sk INTEGER, 
	constraint fk_fct_campaigns 
		foreign key (campaign_sk) 
		references normalized_star.dim_campaigns(campaign_sk), 
		
	-- Note: "sales_date" is renamed to "sales_datetime" here (data gives timestamps not just dates) 
	sales_datetime TIMESTAMP without TIME zone, 
	
	-- precision of 8 likely not needed, more defensive 
	total_amount numeric(8,2) 
); 