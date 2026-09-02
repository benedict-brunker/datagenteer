from typing import List, Optional, Union

from langchain_community.utilities import SQLDatabase
from langchain_core.tools import tool
from sqlalchemy import create_engine, text

from datagenteer.config.settings import settings


def _discover_schemas() -> List[str]:
    """Return all schemas to scan: source schemas, schema_context schemas, and prefix sandboxes."""
    prefix = settings.schema_prefix
    core_schemas = {
        "bronze_denormalized",
        "bronze_normalized",
        *settings.schema_context,
    }
    try:
        engine = create_engine(settings.pg_uri)
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT schema_name FROM information_schema.schemata "
                    "WHERE schema_name = ANY(:cores) "
                    "   OR schema_name LIKE :prefix_n "
                    "   OR schema_name LIKE :prefix_d "
                    "   OR schema_name = :prefix "
                    "ORDER BY schema_name"
                ),
                {
                    "cores": list(core_schemas),
                    "prefix_n": f"{prefix}_n_%",
                    "prefix_d": f"{prefix}_d_%",
                    "prefix": prefix,
                },
            ).fetchall()
        return [row[0] for row in rows]
    except Exception as exc:
        print(f"\033[91m[DB_SCANNER] Schema discovery failed ({exc}); falling back to core schemas.\033[0m")
        return sorted(core_schemas)


@tool
def get_schema(table_names: Optional[Union[str, List[str]]] = None) -> str:
    """Retrieve database schema and metadata across all data layers.

    Scans all core schemas (bronze_denormalized, bronze_normalized, schema_context)
    plus dbt sandbox schemas. Pass a comma-separated list of table names to filter,
    or omit to retrieve everything.
    """
    COLOR_MAGENTA = "\033[95m"
    COLOR_RESET = "\033[0m"

    if isinstance(table_names, list):
        table_names = ",".join(str(t) for t in table_names if t)

    tables_requested = (
        [t.strip() for t in table_names.split(",")] if table_names else None
    )

    def safe_get_info(db_instance: SQLDatabase, schema_name: str) -> str:
        usable = db_instance.get_usable_table_names()
        if not usable:
            return f"=== SCHEMA: {schema_name} ===\n(No tables found)\n"
        if tables_requested:
            valid = [t for t in tables_requested if t in usable]
            if not valid:
                return f"=== SCHEMA: {schema_name} ===\n(Requested tables not in this schema)\n"
            return (
                f"=== SCHEMA: {schema_name} ===\n"
                + db_instance.get_table_info(table_names=valid)
                + "\n"
            )
        return f"=== SCHEMA: {schema_name} ===\n" + db_instance.get_table_info() + "\n"

    try:
        schemas = _discover_schemas()
        sections = []
        for schema_name in schemas:
            db = SQLDatabase.from_uri(settings.pg_uri, schema=schema_name)
            sections.append(safe_get_info(db, schema_name))
        result = "\n".join(sections)
        print(
            f"\n{COLOR_MAGENTA}[DB_SCANNER] Dynamic scan complete "
            f"({len(schemas)} schema(s): {', '.join(schemas)}).{COLOR_RESET}"
        )
        return result
    except Exception as exc:
        return f"Error fetching schema: {exc}"
