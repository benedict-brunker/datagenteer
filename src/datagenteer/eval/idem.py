# idem.py 

# Evaluation modules to test idempotency (aka reproducibility) between data warehouse builsd. 


# -- Dependencies -- # 

import psycopg2
import json 
from python-dotenv import load_dotenv 
import os 


def count_rows(schemas): 
    """
    Count the number of rows for given schemas. 

    """
    # Load environment variables from the .env file 
    load_dotenv() 

    conn = psycopg2.connect(
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("USER"), 
        password=os.getenv("DB_PASSWORD"), 
        host=os.getenv("HOST"),
        port=os.getenv("PORT") 
    )

    cur = conn.cursor() 

    fstring = "(%s" 
    for f in (len(schemas) - 1): 
        fstring += ", %s" 
    fstring += ")"

    # Retrieve all tables from target schemas 
    cur.execute_many(f"""
SELECT table_schema, table_name 
FROM information_schema.tables 
WHERE table_schema IN (%s)
    """, schemas 
    )

    tables = cur.fetchall() 

    results = [] 

    for s, t in tables: 
        cur.execute("SELECT COUNT(*) FROM %s.%s", (s, t)) 
        count = cur.fetchone()[0] 

        results.append({
            "schema": schema, 
            "table": table, 
            "row_count": count 
        }) 

    with open("row_counts_run1.json", "w") as f: 
        json.dump(results, f, indent=2) 

    conn.close() 