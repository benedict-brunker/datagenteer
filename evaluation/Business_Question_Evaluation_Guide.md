# Business Question Evaluation 

> This document contains advice on evaluating business queries, table outputs and explanations, focussing on pitfalls observed so far, and what to keep your eyes peeled for. 

## General Rules 

- For the `Cannot answer question` criterion, avoid double-penalizing absent or incorrect metrics, since metrics have their own criterion. For this criterion, focus on the more holistic table structure, including elements such as: 

    - Correctness of grain 
    - Selection of attributes 
    - Names of columns 
    - Correct ordering 

- Give benefit of the doubt to participant. The scoring framework is harsh -- there are many ways to lose points. Avoid too much nitpicking. 


## Question 1 

```
How has sales activity changed month-on-month across the company as a whole?

For each month, find: 

* The total transaction volume 
* The total number of customers making transactions 
* The average sales amount per transaction 
* The total sales amount 

Order the output by month. 
``` 

- Number of rows: 12, so long as warehouse contains only one year of data. 
    Grain should be per-month. 

- Participants are likely to keep the month as a timestamp, which isn't friendly to end-users; apply minor penalty. The month-year name, e.g. 'January-2024' or 'Jan-24' are ideal; something like '1-2024' is also fine. 


## Question 2

```
Who were the top-spending customers annually at each store? 

Provide the following: 

* The name and location of the store
* The name and residential location of the customer 
* The customer segment they belong to 

Regarding the customer's spending behaviour at that store, provide: 

* The total amount spent 
* The total number of purchases
* The average spend per purchase
* The category of product on which they spent the most 
* The total amount spent on that category of product 

Order the output by total amount spent, from most to least.  
``` 

- Grain should be per-store, so long as we have only one year of data. Keep an eye out for duplicate rows. 

- If participant sticks strictly to the denormalized table, the following attributes will be missing: 

    -- Store name 
    -- Customer name 
    -- Customer residential location 

If `customer_sk`, `customer_id`, `store_sk` or `store_id` are provided instead, *APPLY NO PENALTY* 


## Question 3 

```
Which stores, for the most recent (completed) quarter, performed least well compared with the previous quarter? 

For each store, provide: 

* The total sales amount for the previous quarter 
* The total sales amount for the most recent quarter 
* The absolute change in sales amount 
* The percentage change in sales amount 
* The total transaction volume for the previous quarter
* The total transaction volume for the most recent quarter 
* The absolute change in transaction volume 
* The percentage change in transaction volume 
* The category of product for which the percentage decrease in sales amount was greatest, or percentage increase was lowest (provide both the category and the measure) 
* The category of product for which the percentage decrease in sales volume was greatest, or percentage increase was lowest (provide both the category and the measure) 

Order the results by the percentage change to sales amount for stores, from largest percentage decrease (or lowest percentage increase) to highest percentage increase. 
```

- Grain should be per-store 

- Make sure category of product is included. There should be two categories. 

- Watch for 0s in the `percentage change in transaction volume` column: analysts are likely to trip up on integer division. If `current month transaction volume`  and `previous month transaction volume` are both integers, Postgres will round down small results to 0. 

- Watch for unhelpfully named columns, e.g. `transaction_volume` to mean `current_month_transaction_volume` is not optimally clear. 



## Question 4 

```
Who were the best performing salespersons at the company overall, month-on-month, relative to their peers? 

For each salesperson who was active in that month, provide: 

(Attributes: 1 > n > 4) 
* Their name 
* The store at which they work 
* The name of their manager 

(Derived metrics: n=10) 
* Their total sales amount that month
* Their total number of sales that month
* The average sales amount for all salespersons that month 
* The average number of sales for all salespersons that month 
* Their sales amount as a percentage of the all-company average
* Their sales number as a percentage of the all-company average
* The average sales amount for all *other* salespersons at that store. 
* The average number of sales for all *other* salespersons at that store. 
* Their sales amount as a percentage of the store-wide average
* Their sales number as a percentage of the store-wide average

(Bins) 
Class each salesperson into the following categories according to their performance that month in terms of total sales amount: 

* Top 10%: "Exceeds Expectations"
* Top 60-90%: "Above Average"
* 40%-60%: "Average"
* 10%-40%: "Below Average"
* Bottom 10%: "Underperformer" 

(Lagged permutation to bin label) 
If a salesperson was classed into the "Underperformer" category for at least two consecutive months, label them instead as "Chronic Underperformer".  

(Order) 
Order the output by year-month ascending, then by total sales amount descending. 
``` 

- Salesperson names don't exist in denormalized table; for experiment 0 apply no penalty if "salesperson_sk" or "salesperson_id" is retained. 

- If months remain as timestamps, apply (at least) Minor penalty to "Cannot answer question" criterion  

- Expected number of metrics: 10 

- The part of the question that says "for each salesperson *who was active in that month*" seems to imply that an explicit filtering category like `active` needs to be calculated -- it actually doesn't so long as "salesperson_sk" is pulled from the facts table grouped by months, the filtering is automatic. There are 2000 salespersons in the base dataset, so there are 24,000 salesperson x month combinations. But *one* salesperson didn't make a sale in *one* month, so if the resulting query has 23,999 rows -- that is correct. 

