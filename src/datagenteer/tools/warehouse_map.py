from typing import List, Optional, Union

from langchain_core.tools import tool
from sqlalchemy import create_engine, text

from datagenteer.config.settings import settings


def _get_engine():
    return create_engine(settings.pg_uri)


def _discover_project_schemas() -> List[str]:
    """Discover warehouse schemas relevant to the project.

    Includes: fixed raw source schemas, the schema_context schemas from settings,
    and any schemas matching the configured schema_prefix.
    """
    engine = _get_engine()
    prefix = settings.schema_prefix

    exact_names = list({
        "bronze_denormalized",
        "bronze_normalized",
        *settings.schema_context,
    })
    prefixes = [f"{prefix}_"]

    conditions = []
    params: dict = {}
    for i, name in enumerate(exact_names):
        key = f"name_{i}"
        conditions.append(f"schema_name = :{key}")
        params[key] = name
    for i, p in enumerate(prefixes):
        key = f"prefix_{i}"
        conditions.append(f"schema_name LIKE :{key}")
        params[key] = f"{p}%"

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
    if table_names is None:
        return None
    if isinstance(table_names, list):
        cleaned = [str(t).strip() for t in table_names if str(t).strip()]
        return cleaned or None
    cleaned = [t.strip() for t in table_names.split(",") if t.strip()]
    return cleaned or None


@tool
def warehouse_map(
    schema_names: Optional[Union[str, List[str]]] = None,
    table_names: Optional[Union[str, List[str]]] = None,
) -> str:
    """Inspect the project warehouse structure across the relevant schemas.

    Args:
        schema_names: currently unused; reserved for future schema filtering
        table_names: optional table name, comma-separated names, or list of names
            Example: "raw_customers, g_fct_sales"

    Returns:
        Readable text summary of schemas, tables/views, and columns.
    """
    requested_tables = _normalise_requested_tables(table_names)
    engine = _get_engine()
    schemas = _discover_project_schemas()

    if not schemas:
        return "No project schemas were found."

    output_sections = []

    with engine.connect() as conn:
        for schema_name in schemas:
            if requested_tables:
                table_query = text("""
                    SELECT table_schema, table_name, table_type
                    FROM information_schema.tables
                    WHERE table_schema = :schema_name
                      AND table_name = ANY(:table_names)
                    ORDER BY table_name;
                """)
                table_rows = conn.execute(
                    table_query,
                    {"schema_name": schema_name, "table_names": requested_tables},
                ).fetchall()
            else:
                table_query = text("""
                    SELECT table_schema, table_name, table_type
                    FROM information_schema.tables
                    WHERE table_schema = :schema_name
                    ORDER BY table_name;
                """)
                table_rows = conn.execute(
                    table_query, {"schema_name": schema_name}
                ).fetchall()

            if not table_rows:
                msg = "No requested tables found in this schema." if requested_tables else "No tables or views found."
                output_sections.append(f"=== SCHEMA: {schema_name} ===\n{msg}\n")
                continue

            schema_lines = [f"=== SCHEMA: {schema_name} ==="]
            for table_row in table_rows:
                table_name = table_row[1]
                table_type = table_row[2]
                schema_lines.append(f"\nTABLE: {schema_name}.{table_name} ({table_type})")

                column_query = text("""
                    SELECT column_name, data_type
                    FROM information_schema.columns
                    WHERE table_schema = :schema_name AND table_name = :table_name
                    ORDER BY ordinal_position;
                """)
                column_rows = conn.execute(
                    column_query, {"schema_name": schema_name, "table_name": table_name}
                ).fetchall()

                if not column_rows:
                    schema_lines.append("  - No columns found")
                    continue
                for column_name, data_type in column_rows:
                    schema_lines.append(f"  - {column_name}: {data_type}")

            output_sections.append("\n".join(schema_lines) + "\n")

    return "\n".join(output_sections)
