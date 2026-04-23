import os
from typing import List, Optional, Union

from langchain_core.tools import tool
from sqlalchemy import create_engine, text

##-----------------------------environment setup-----------------------------
from app.config.load_env_vars import load_env_vars
load_env_vars()

#read the Postgres connection 
POSTGRES_URI = os.getenv("POSTGRES_URI")



##-----------------------------internal helpers-----------------------------
def _get_engine():
    """
    Create and return a SQLAlchemy engine.
    """
    if not POSTGRES_URI:
        raise ValueError("POSTGRES_URI was not found in environment variables.")
    return create_engine(POSTGRES_URI)


def _discover_project_schemas() -> List[str]:
    """
    Discover the warehouse schemas relevant to the project.

    This includes:
    - selected exact schema names
    - selected schema families identified by prefixes
    """
    engine = _get_engine()

    #Exact schema names to include
    exact_names = [
        "bronze_denormalized",
        "bronze_normalized",
        "agt_abg"
    ]

    #Prefix-based schema families to include
    prefixes = [
        "agt_abg_",
    ]

    conditions = []
    params = {}

    #add exact-name filters
    for i, name in enumerate(exact_names):
        key = f"name_{i}"
        conditions.append(f"schema_name = :{key}")
        params[key] = name

    #add prefix filters
    for i, prefix in enumerate(prefixes):
        key = f"prefix_{i}"
        conditions.append(f"schema_name LIKE :{key}")
        params[key] = f"{prefix}%"

    where_clause = " OR ".join(conditions)

    query = text(f"""
        SELECT schema_name
        FROM information_schema.schemata
        WHERE {where_clause}
        ORDER BY schema_name;
    """)

    with engine.connect() as conn:
        rows = conn.execute(query, params).fetchall()

    return [row[0] for row in rows]


def _normalise_requested_tables(
    table_names: Optional[Union[str, List[str]]]
) -> Optional[List[str]]:
    """
    Normalise the tool input into a clean Python list of table names.

    Supported inputs:
    - None
    - one string: "raw_customers"
    - comma-separated string: "raw_customers, raw_sales"
    - list: ["raw_customers", "raw_sales"]
    """
    if table_names is None:
        return None

    if isinstance(table_names, list):
        cleaned = [str(t).strip() for t in table_names if str(t).strip()]
        return cleaned or None

    cleaned = [t.strip() for t in table_names.split(",") if t.strip()]
    return cleaned or None



##############################------TOOLS------##############################

##-----------------------------warehouse map-----------------------------
@tool
def warehouse_map(
    schema_names: Optional[Union[str, List[str]]] = None,
    table_names: Optional[Union[str, List[str]]] = None
) -> str:
    """
    Inspect the project warehouse structure across the relevant schemas.

    Args:
        schema_names: currently unused; reserved for future schema filtering
        table_names: optional table name, comma-separated names, or list of names
            Example: "raw_customers, g_fct_sales"

    Returns:
        Readable text summary of schemas, tables/views, and columns.
    """
    requested_tables = _normalise_requested_tables(table_names)
    engine = _get_engine()

    #discover all project schemas.
    schemas = _discover_project_schemas()

    if not schemas:
        return "No project schemas were found."

    output_sections = []

    with engine.connect() as conn:
        for schema_name in schemas:
            #f specific tables were requested, return metadata only for those
            if requested_tables:
                table_query = text("""
                    SELECT
                        table_schema,
                        table_name,
                        table_type
                    FROM information_schema.tables
                    WHERE table_schema = :schema_name
                      AND table_name = ANY(:table_names)
                    ORDER BY table_name;
                """)

                table_rows = conn.execute(
                    table_query,
                    {
                        "schema_name": schema_name,
                        "table_names": requested_tables,
                    },
                ).fetchall()
            else:
                # Otherwise return all tables/views in this schema.
                table_query = text("""
                    SELECT
                        table_schema,
                        table_name,
                        table_type
                    FROM information_schema.tables
                    WHERE table_schema = :schema_name
                    ORDER BY table_name;
                """)

                table_rows = conn.execute(
                    table_query,
                    {"schema_name": schema_name},
                ).fetchall()

            #if no matching tables were found, record that in the output
            if not table_rows:
                if requested_tables:
                    output_sections.append(
                        f"=== SCHEMA: {schema_name} ===\n"
                        f"No requested tables found in this schema.\n"
                    )
                else:
                    output_sections.append(
                        f"=== SCHEMA: {schema_name} ===\n"
                        f"No tables or views found.\n"
                    )
                continue

            #build one readable section for this schema.
            schema_lines = [f"=== SCHEMA: {schema_name} ==="]

            for table_row in table_rows:
                table_name = table_row[1]
                table_type = table_row[2]

                schema_lines.append(f"\nTABLE: {schema_name}.{table_name} ({table_type})")

                #retrieve columns and data types for each table/view
                column_query = text("""
                    SELECT
                        column_name,
                        data_type
                    FROM information_schema.columns
                    WHERE table_schema = :schema_name
                      AND table_name = :table_name
                    ORDER BY ordinal_position;
                """)

                column_rows = conn.execute(
                    column_query,
                    {
                        "schema_name": schema_name,
                        "table_name": table_name,
                    },
                ).fetchall()

                if not column_rows:
                    schema_lines.append("  - No columns found")
                    continue

                for column_name, data_type in column_rows:
                    schema_lines.append(f"  - {column_name}: {data_type}")

            output_sections.append("\n".join(schema_lines) + "\n")

    return "\n".join(output_sections)