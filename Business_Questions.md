# Business Questions 

Following any refactoring of the database, these analytical questions must be answered in the form of SQL queries. Each query must generate a single table in answer to a single question. 

These queries are to be composed as *.sql files within the `dbt` model which you are working on. Each question must be answered in its own *.sql file. The naming conventions for these files are as follows: 

*q\<n>_\<s>.sql* 

Where:

* <i>n</i> is the question's number. 

* <i>s</i> is the source schema, which can be either <b>n</b> for the normalized star schema, or <b>d</b> for the denormalized table. 

These files are contained in the following folder location within the dbt repository: 

    models > <source_schema> > gold > mart 

The *source_schema* is either *normalized* or *denormalized*. 

Whether you will update files for the normalized or denormalized schema will depend on: 

- Your instructions. 
- Whether a refactoring is necessary. 
- Whether a refactoring might improve accuracy, latency or interpretability.

If information needed to answer the query is not available in the source schema, do the following: 

1. Produce the table with information that will make this information easier to link to the query later, for example, by preserving identifying keys in the output. 

2. Use your best judgment in providing related information instead. 

3. Alert your colleagues and superiors to the misalignment between reporting needs and upstream data sources. 

DO NOT INVENT OR GENERATE YOUR OWN DATA IN TRYING TO ANSWER A QUESTION. 



## Question 1 

How has sales activity changed month-on-month across the company as a whole?

For each month, find: 

* The total transaction volume 
* The total number of customers making transactions 
* The average sales amount per transaction 
* The total sales amount 

Order the output by month. 


## Question 2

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


## Question 3 

