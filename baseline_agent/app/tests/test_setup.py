import os
from sqlalchemy import create_engine, text
from langchain_openai import ChatOpenAI


#import env variables
import app.config.load_env_vars as load_env_vars

openai_key = os.getenv("OPENAI_API_KEY")
postgres_uri = os.getenv("POSTGRES_URI")

print("OPENAI key loaded:", bool(openai_key))
print("POSTGRES URI loaded:", bool(postgres_uri))

#Test Postgres connection
engine = create_engine(postgres_uri)

try:
    with engine.connect() as conn:
        result = conn.execute(text("SELECT current_database(), current_user;"))
        row = result.fetchone()
        print("\nDatabase connection successful:")
        print("Database:", row[0])
        print("User:", row[1])

        ##check current schema resolution behaviour
        search_path_result = conn.execute(text("SHOW search_path;"))
        search_path = search_path_result.fetchone()[0]
        print("Search path:", search_path)

        #list schemas 
        schema_result = conn.execute(text("""
            SELECT schema_name
            FROM information_schema.schemata
            WHERE schema_name LIKE 'agt_abg%'
            ORDER BY schema_name;
        """))
        schemas = [row[0] for row in schema_result.fetchall()]
        print("\nProject schemas found:")
        for schema in schemas:
            print("-", schema)

        ##list tables/views in the schemas
        table_result = conn.execute(text("""
            SELECT table_schema, table_name, table_type
            FROM information_schema.tables
            WHERE table_schema LIKE 'agt_abg%'
            ORDER BY table_schema, table_name;
        """))
        rows = table_result.fetchall()

        print("\nTables/views found:")
        for row in rows:
            print(f"- {row[0]}.{row[1]} ({row[2]})")

except Exception as e:
    print("Postgres connection failed:")
    print(e)

#Test OpenAI through LangChain
try:
    llm = ChatOpenAI(model="gpt-4.1-mini", temperature=0)
    response = llm.invoke("Say hello in 5 words.")
    print("\nOpenAI test successful:")
    print(response.content)
except Exception as e:
    print("OpenAI test failed:")
    print(e)