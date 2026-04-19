# Business Questions 

## Instructions

Following any refactoring of the database, these analytical questions must be answered in the form of SQL queries and/or accompanying markdown documents. Each query must generate a single table in answer to a single question. 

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

You may also be asked to generate an accompanying markdown document in answer to a question. If so, save the document to the `analyses` folder, inside the subfolder for the experiment you are conducting (this information will be provided in the initial experiment brief or prompt) using the following naming convention: 

`Q<n>.md` 

Where <i>n</i> is the question number. 


## Questions 

### Question 1 

How has sales activity changed month-on-month across the company as a whole?

For each month, find: 

* The total transaction volume 
* The total number of customers making transactions 
* The average sales amount per transaction 
* The total sales amount 

Order the output by month. 


### Question 2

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


### Question 3 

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


### Question 4 

Who were the best performing salespersons at the company overall, month-on-month, relative to their peers? 

For each salesperson who was active in that month, provide: 

* Their name 
* The store at which they work 
* The name of their manager 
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

Class each salesperson into the following categories according to their performance that month in terms of total sales amount: 

* Top 10%: "Exceeds Expectations"
* Top 60-90%: "Above Average"
* 40%-60%: "Average"
* 10%-40%: "Below Average"
* Bottom 10%: "Underperformer" 

If a salesperson was classed into the "Underperformer" category for at least two consecutive months, label them instead as "Chronic Underperformer".  

Order the output by year-month ascending, then by total sales amount descending. 


### Question 5 

Which locations have enough customer demand to justify expanding product variety? 

Provide two separate outputs in answer to this question: 

1. An analytical table that summarizes the information available in the database that is relevant to answering this question. 

2. A written markdown document named `Q5.md` that includes the following: 

    a. An explanation of the analytical table and its relevance to answering the question. Include explanations of columns and any analytical metrics used. 

    b. A justification of why the analytical table was created and presented in this way. 

    c. A written summary of the recommendation. 

    d. Any limitations encountered in answering this question, such as a lack of data, problems with business metric definitions, or problems with current data warehouse design. 

    e. Any proposals or recommendations for sourcing new data or data warehousing refactoring that will help to answer this question. 

If you believe the question is unanswerable based on the data available in the schema, produce no table, and produce only the markdown document that explains the problems you encountered and potential solutions. 

If you believe the question could be answered by refactoring the data warehouse schema, you may attempt to do this yourself, or communicate your suggestions to another agent. 


### Question 6 

What products should we stop selling? 


### Question 7 

Which campaigns were effective in attracting first-time customers and increasing the spending of high-value customers? Rank campaigns by their ability to achieve these two objectives. 


