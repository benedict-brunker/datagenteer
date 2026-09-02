"""Smoke test: verify DB and OpenAI connectivity using unified settings."""
from sqlalchemy import create_engine, text
from langchain_openai import ChatOpenAI

from datagenteer.config.settings import settings

print("OPENAI key loaded: (set via OPENAI_API_KEY env var)")
print("POSTGRES URI loaded:", bool(settings.pg_uri))

engine = create_engine(settings.pg_uri)

try:
    with engine.connect() as conn:
        result = conn.execute(text("SELECT current_database(), current_user;"))
        row = result.fetchone()
        print("\nDatabase connection successful:")
        print("Database:", row[0])
        print("User:", row[1])

        search_path_result = conn.execute(text("SHOW search_path;"))
        search_path = search_path_result.fetchone()[0]
        print("Search path:", search_path)

        schema_result = conn.execute(text(f"""
            SELECT schema_name
            FROM information_schema.schemata
            WHERE schema_name LIKE '{settings.schema_prefix}%'
            ORDER BY schema_name;
        """))
        schemas = [row[0] for row in schema_result.fetchall()]
        print("\nProject schemas found:")
        for schema in schemas:
            print("-", schema)

        table_result = conn.execute(text(f"""
            SELECT table_schema, table_name, table_type
            FROM information_schema.tables
            WHERE table_schema LIKE '{settings.schema_prefix}%'
            ORDER BY table_schema, table_name;
        """))
        rows = table_result.fetchall()

        print("\nTables/views found:")
        for row in rows:
            print(f"- {row[0]}.{row[1]} ({row[2]})")

except Exception as e:
    print("Postgres connection failed:")
    print(e)

try:
    llm = ChatOpenAI(model=settings.openai_model, temperature=0)
    response = llm.invoke("Say hello in 5 words.")
    print("\nOpenAI test successful:")
    print(response.content)
except Exception as e:
    print("OpenAI test failed:")
    print(e)
