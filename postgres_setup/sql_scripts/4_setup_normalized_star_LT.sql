-- Loading and Transformation 
-- FROM normalized staging schema TO normalized star table shells 

-- Note: for primary key conflicts, current logic just skips 
-- So this LT pipeline isn't really geared yet for handling SCDs 

-- Dates Dimension 
insert into normalized_star.dim_dates (
	full_date, 
	date_sk, 
	year, 
	month, 
	day, 
	weekday, 
	quarter 
	) 
select 
	TO_DATE(full_date, 'YYYY/MM/DD'),
	date_sk::INT, 
	year::smallint, 
	month::smallint, 
	day::smallint, 
	weekday::smallint, 
	quarter::smallint 
from normalized_staging.dim_dates
where full_date is not null
on conflict (date_sk) 
do nothing;
	
select * from normalized_star.dim_dates limit 10;  

select 
	(select COUNT(*) from normalized_staging.dim_dates) as n_staging, 
	(select COUNT(*) from normalized_star.dim_dates) as n_star;

-- Products 
insert into normalized_star.dim_products (
	product_sk,
	product_id, 
	product_name, 
	category,
	brand,
	origin_location
	) 
select 
	product_sk::INT, 
	product_id::varchar(10), 
	product_name,
	category,
	brand,
	origin_location
from normalized_staging.dim_products 
where product_sk is not null 
and product_id is not null
on conflict (product_sk) 
do nothing; 


-- Campaigns Dimension 
insert into normalized_star.dim_campaigns ( 
	campaign_sk, 
	campaign_id, 
	campaign_name, 
	start_date_sk, 
	end_date_sk, 
	campaign_budget
	) 
select 
	cmp.campaign_sk::INT, 
	TRIM(UPPER(cmp.campaign_id))::VARCHAR(15), 
	cmp.campaign_name, 
	start_dt.date_sk, 
	end_dt.date_sk, 
	cmp.campaign_budget::INT 
from normalized_staging.dim_campaigns cmp 
-- must be key match to be valid 
inner join normalized_star.dim_dates start_dt 
	on cmp.start_date_sk::int = start_dt.date_sk 
inner join normalized_star.dim_dates end_dt 
	on cmp.end_date_sk::int = end_dt.date_sk
where campaign_sk is not null 
and campaign_id is not null and campaign_id ~ '^CAMP_[0-9]{3}$'
on conflict (campaign_sk) 
do nothing;


-- Customers Dimension 
insert into normalized_star.dim_customers (
	customer_sk, 
	customer_id, 
	first_name,
	last_name,
	email, 
	residential_location, 
	customer_segment
)
select 
	customer_sk::INT, 
	customer_id::VARCHAR(15), 
	TRIM(INITCAP(first_name)), 
	TRIM(INITCAP(last_name)), 
	TRIM(email),
	TRIM(INITCAP(residential_location)), 
	TRIM(INITCAP(customer_segment)) 
from normalized_staging.dim_customers 
where customer_sk is not null 
and customer_id is not null and customer_id ~ '^CUST_[0-9]{5,11}' -- Allows ID strings to grow up to 16 characters total, enforces minimum of 10 characters 
-- Minimal email format filter: must have one and only one @, any number of characters either side, at least one . after @, only letters in domain, no spaces
-- Nulls allowed (email may not be collected or may be malformed and so deleted) 
and (email is null or email ~ '^[^\s@]+@[^\s@]+\.[a-zA-Z]{2,}$')
on conflict (customer_sk) 
do nothing; 
-- Notes: 
--	residential_location: 
-- 		for now, no constraint for residential_location 
-- 		for a fully normalized database (silver layer, not star), locations should have their own dimension 
-- 		conceivably more data on residential_location could be collected, like actual addresses for shipping, card payments 

-- 	customer_segment: 
--		currently no constraint on customer_segment, although underlying dim table only contains 10 values 
-- 		for a fully normalized database (silver layer), customer_segment would have its own table I think? 
-- 		if constraints were added it should be with reference to a separate table like that? (Slowly Changing Dimensions) 
-- 		we should think about how customer_segment values would be inferred from transaction behaviour (SCD) 



-- Salespersons Dimension 
insert into normalized_star.dim_salespersons (
	salesperson_sk, 
	salesperson_id, 
	salesperson_name, 
	salesperson_role 
) 
select 
	salesperson_sk::INT, 
	TRIM(UPPER(salesperson_id))::varchar(8), 
	TRIM(INITCAP(salesperson_name)), 
	TRIM(INITCAP(salesperson_role)) 
from normalized_staging.dim_salespersons 
where salesperson_sk is not null 
--salesperson_id cannot be null and must be formatted as "SP" followed by 5-6 numbers 
and salesperson_id is not null and TRIM(UPPER(salesperson_id)) ~ '^SP[0-9]{5,6}'
on conflict (salesperson_sk) 
do nothing;
-- Note: further constraints on salesperson_role would not need to be referenced to a separate dimension for that attribute (3NF) 


-- Stores Dimension 
insert into normalized_star.dim_stores (
	store_sk, 
	store_id, 
	store_name, 
	store_type, 
	store_location, 
	store_manager_sk
) 
select 
	stores.store_sk::INT, 
	stores.store_id::varchar(15), 
	-- data cleaning or standardization beyond trimming for store_name is tricky because most names are CamelCase, e.g. "TechWorld" 
	-- but it's not clear if this is a real constraint or just a consistent pattern 
	TRIM(stores.store_name), 
	-- Although there are currently only 3 values for store_type, adding a constraint seems inappropriate at this layer 
	-- If a constraint is added it should probably be by reference to a separate store_type dim table in a silver layer 
	TRIM(INITCAP(stores.store_type)),
	-- For a silver layer you might decompose this into a dim_locations table 
	TRIM(INITCAP(stores.store_location)),  
	-- Link to salespersons lookup table to ensure records can be referenced 
	-- if no match in dim_salespersons, fall back to underlying stores.store_manager_sk 
	coalesce(sp.salesperson_sk, stores.store_manager_sk::int) 
from normalized_staging.dim_stores stores 
-- left join to allow nulls for store_manager_sk 
-- e.g. to allow cases where a new store is added to the dimension, but a manager has not yet been assigned
left join normalized_star.dim_salespersons sp 
	on stores.store_manager_sk::int = sp.salesperson_sk
where stores.store_sk is not null 
-- relatively hard constraint on store_id, because currently only goes up to 500, and 5 digits will allow up to 99999
and store_id is not null and store_id ~ '^STR_[0-9]{5}$'
on conflict (store_sk) 
do nothing; 


-- Facts table 
insert into normalized_star.fact_sales ( 
	sales_sk, 
	sales_id, 
	customer_sk, 
	product_sk, 
	store_sk, 
	salesperson_sk, 
	campaign_sk,
	sales_datetime, 
	total_amount 
) 
select 
-- Fact IDs 
	fct.sales_sk::BIGINT, 
	fct.sales_id, 
-- Foreign Keys 
	coalesce(cst.customer_sk, fct.customer_sk::int), 
	coalesce(prd.product_sk, fct.product_sk::int), 
	coalesce(str.store_sk, fct.store_sk::int), 
	coalesce(sps.salesperson_sk, fct.salesperson_sk::int),
	coalesce(cmp.campaign_sk, fct.campaign_sk::int), 
-- Factual measures
	fct.sales_date::TIMESTAMP, 
	fct.total_amount::numeric(8,2) 
from normalized_staging.fact_sales fct 
-- Note: NULL foreign keys ARE allowed here, so LEFT JOINs
-- 	And we fall back to the facts table ID if no match found in dimension
-- 	E.g. it's possible a sale is made but we lack information on customer, product etc. 
-- 	In those cases it doesn't necessarily make sense to exclude the record 
-- Customers 
left join normalized_star.dim_customers cst 
	on fct.customer_sk::int = cst.customer_sk 
-- Products 
left join normalized_star.dim_products prd 
	on fct.product_sk::int = prd.product_sk 
-- Stores 
left join normalized_star.dim_stores str 
	on fct.store_sk::int = str.store_sk 
-- Salespersons 
left join normalized_star.dim_salespersons sps 
	on fct.salesperson_sk::int = sps.salesperson_sk 
-- Campaigns 
left join normalized_star.dim_campaigns cmp 
	on fct.campaign_sk::int = cmp.campaign_sk 
where sales_sk is not null 
and sales_id is not null
on conflict (sales_sk) 
do nothing; 