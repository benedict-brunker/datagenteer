import os
from typing import List, Optional, Union
from dotenv import load_dotenv
from langchain_community.utilities import SQLDatabase
from langchain_core.tools import tool
from sqlalchemy import create_engine, text

load_dotenv()

DB_URI = os.getenv("DB_URI", "postgresql+psycopg2://postgres:ilab@localhost:5433/iLab")

# Core schemas always included regardless of what is in the DB
_CORE_SCHEMAS = {"normalized_star", "denormalized", "normalized_staging", "agt_ws"}

# Fallback connections for the three core schemas (kept for backwards-compat with
# any code that imports them directly, but get_schema no longer uses them as a
# fixed list — schema discovery is now dynamic).
db_star = SQLDatabase.from_uri(DB_URI, schema="normalized_star")
db_denorm = SQLDatabase.from_uri(DB_URI, schema="denormalized")
db_staging = SQLDatabase.from_uri(DB_URI, schema="normalized_staging")
db_default = SQLDatabase.from_uri(DB_URI)


def _discover_schemas() -> List[str]:
    """Return all schemas to scan: core schemas + agt_ws_n_* sandboxes + agt_ws_d_* sandboxes."""
    try:
        engine = create_engine(DB_URI)
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT schema_name FROM information_schema.schemata "
                    "WHERE schema_name = ANY(:cores) "
                    "   OR schema_name LIKE 'agt_ws_n_%' "
                    "   OR schema_name LIKE 'agt_ws_d_%' "
                    "   OR schema_name = 'agt_ws' "
                    "ORDER BY schema_name"
                ),
                {"cores": list(_CORE_SCHEMAS)},
            ).fetchall()
        return [row[0] for row in rows]
    except Exception as exc:
        # Fallback: return only the three core schemas so the tool never silently
        # returns empty results on a connection error.
        print(f"\033[91m[DB_SCANNER] Schema discovery failed ({exc}); falling back to core schemas.\033[0m")
        return sorted(_CORE_SCHEMAS)


@tool
def get_schema(table_names: Optional[Union[str, List[str]]] = None) -> str:
    """Retrieve database schema and metadata across all data layers.

    Scans all core schemas (normalized_star, denormalized, normalized_staging, agt_ws)
    plus dbt sandbox schemas (agt_ws_n_* and agt_ws_d_*). Pass a comma-separated list
    of table names to filter, or omit to retrieve everything."""
    COLOR_MAGENTA = "\033[95m"
    COLOR_RESET = "\033[0m"

    # Sanitize: LLM may pass a list instead of a comma-separated string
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
            db = SQLDatabase.from_uri(DB_URI, schema=schema_name)
            sections.append(safe_get_info(db, schema_name))

        result = "\n".join(sections)
        print(
            f"\n{COLOR_MAGENTA}[DB_SCANNER] Dynamic scan complete "
            f"({len(schemas)} schema(s): {', '.join(schemas)}).{COLOR_RESET}"
        )
        return result
    except Exception as exc:
        return f"Error fetching schema: {exc}"
