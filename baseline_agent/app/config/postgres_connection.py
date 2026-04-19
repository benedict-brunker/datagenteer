
import os 
from langchain_community.utilities import SQLDatabase
from sqlalchemy import create_engine, text

##import env variables
from app.config.load_env_vars import load_env_vars
load_env_vars()

#connection string
postgres_uri=os.getenv("POSTGRES_URI")

if not postgres_uri:
    raise ValueError("POSTGRES_URI was not found in environment variables.")


#build engine
engine = create_engine(postgres_uri)

#databse
db = SQLDatabase(engine=engine)
#print(f"Dialect: {db.dialect}")
#print(f"Available tables: {db.get_usable_table_names()}")

##databse dialect
db_dialect = db.dialect

