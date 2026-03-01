select * from normalized_star.dim_dates limit 10; 

select 
	date_sk, 
	count(*) as duplicate_count 
from normalized_staging.dim_dates 
group by date_sk 
having count(*) > 1; 

select * from normalized_staging.dim_customers limit 10; 

select * from normalized_star.dim_customers limit 10; 

select * from normalized_star.dim_campaigns limit 10; 

select * from normalized_staging.dim_campaigns 
where campaign_id ~ '^CAMP_[0-9]{3}$';

select 
	cmp.campaign_sk::INT, 
	TRIM(UPPER(cmp.campaign_id))::VARCHAR(15), 
	cmp.campaign_name, 
	start_dt.date_sk, 
	end_dt.date_sk, 
	cmp.campaign_budget::INT 
from normalized_staging.dim_campaigns cmp 
inner join normalized_star.dim_dates start_dt 
	on cmp.start_date_sk::int = start_dt.date_sk 
inner join normalized_star.dim_dates end_dt 
	on cmp.end_date_sk::int = end_dt.date_sk 
where campaign_sk is not null 
and campaign_id is not null 
	and campaign_id ~ '^CAMP_[0-9]{3}$'; 

select * from normalized_star.dim_dates limit 10;

select * from normalized_star.dim_products limit 10; 

select * from normalized_star.dim_campaigns limit 10;  

select * from normalized_star.dim_customers limit 10;  

select * from normalized_star.dim_salespersons limit 10;  

select * from normalized_star.dim_stores limit 10;  

select * from normalized_star.fact_sales limit 10;  


-- Business Question Tests 

-- 1. Find the name of the customer who made the largest purchase for each month in 2024, and what they purchased
with max_sales_monthly as (
	select 
		extract(month from sales_datetime) as month, 
		max(customer_sk) as customer_sk, 
		max(product_sk) as product_sk,
		max(total_amount) as highest_sale 
	from normalized_star.fact_sales 
	group by extract(month from sales_datetime)
	) 
select 
	cst.first_name || ' ' || cst.last_name as purchaser, 
	msm.month, 
	prd.product_name, 
	msm.highest_sale
from normalized_star.dim_customers cst 
join max_sales_monthly msm 
	on cst.customer_sk = msm.customer_sk 
join normalized_star.dim_products prd
	on prd.product_sk = msm.product_sk
order by month;

