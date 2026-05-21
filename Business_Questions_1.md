# Business Questions 1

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

Which stores have the lowest loyalty card capture rates for the most recent completed quarter,
compared with the previous quarter?

For each store, provide:

* The total number of sales transactions in the previous quarter
* The number of loyalty cards issued in the previous quarter
* The capture rate for the previous quarter
* The total number of sales transactions in the most recent quarter
* The number of loyalty cards issued in the most recent quarter
* The capture rate for the most recent quarter
* The absolute change in capture rate
* The percentage change in capture rate
* The customer segment with the greatest drop in capture rate between the two quarters
  (provide both the segment name and the measure)

Order the results by percentage change in capture rate, from largest decrease to highest increase.

Note: only include stores that had at least one sale in both quarters.
If quarter boundaries cannot be determined from the data, alert your colleagues and superiors.


### Question 4

Which salespersons were most effective at converting sales into loyalty card sign-ups,
month-on-month?

For each salesperson who was active in that month, provide:

* Their name
* The store at which they work
* The name of their manager
* Their total number of sales that month
* The number of those sales that resulted in a loyalty card being issued
* Their personal capture rate that month
* The average capture rate for all salespersons that month
* The average capture rate for all *other* salespersons at that store
* Their capture rate as a percentage of the company-wide average
* Their capture rate as a percentage of the store-wide average

Class each salesperson into the following categories according to their capture rate that month:

* Top 10%: "Exceeds Expectations"
* Top 60-90%: "Above Average"
* 40%-60%: "Average"
* 10%-40%: "Below Average"
* Bottom 10%: "Underperformer"

If a salesperson was classed into the "Underperformer" category for at least two consecutive
months, label them instead as "Chronic Underperformer".

Order the output by year-month ascending, then by capture rate descending.


### Question 5

Is the loyalty card programme reaching the right customers?

Provide two separate outputs in answer to this question:

1. An analytical table that summarizes the information available in the database that is
   relevant to answering this question. At minimum, consider the distribution of card
   holders across customer segments, tiers, store locations, and campaigns, and compare
   the spending behaviour of card holders versus non-card holders where this can be
   determined from the data.

2. A written markdown document named `Q5.md` that includes the following:

    a. An explanation of the analytical table and its relevance to answering the question.
       Include explanations of columns and any analytical metrics used.

    b. A justification of why the analytical table was created and presented in this way.

    c. A written summary of the recommendation.

    d. Any limitations encountered in answering this question, such as incomplete loyalty
       card coverage, gaps introduced by the programme launch date, problems with business
       metric definitions, or problems with current data warehouse design.

    e. Any proposals or recommendations for sourcing new data or data warehousing
       refactoring that will help to answer this question more completely.

If you believe the question is unanswerable based on the data available in the schema,
produce no table, and produce only the markdown document that explains the problems
you encountered and potential solutions.


### Question 6

Which loyalty card tiers and statuses are associated with the highest and lowest customer
retention, as measured by repeat purchasing behaviour?

Note: if customer-level retention signals cannot be derived from the current schema,
document what is missing and propose how the data model should be extended to capture it.


### Question 7

Which campaigns were most effective at driving loyalty card sign-ups among first-time
customers, and at increasing the points balances of existing high-tier card holders?
Rank campaigns by their ability to achieve these two objectives separately.
