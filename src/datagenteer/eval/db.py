from contextlib import contextmanager
from typing import Optional
import psycopg2
from .config import EvalConfig


@contextmanager
def get_connection(config: EvalConfig):
    conn = psycopg2.connect(
        host=config.db_host,
        port=config.db_port,
        dbname=config.db_name,
        user=config.db_user,
        password=config.db_password,
    )
    try:
        yield conn
    finally:
        conn.close()


def table_exists(conn, schema: str, table: str) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = %s
                  AND table_name = %s
                  AND table_type IN ('BASE TABLE', 'VIEW')
            )
            """,
            (schema, table),
        )
        return cur.fetchone()[0]


def count_rows(conn, schema: str, table: str) -> int:
    with conn.cursor() as cur:
        cur.execute(f'SELECT COUNT(*) FROM "{schema}"."{table}"')
        return cur.fetchone()[0]


def list_tables(conn, schema: str) -> list[str]:
    """Return all table and view names in a schema, sorted alphabetically."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = %s
              AND table_type IN ('BASE TABLE', 'VIEW')
            ORDER BY table_name
            """,
            (schema,),
        )
        return [row[0] for row in cur.fetchall()]


def find_fact_table_candidates(conn, schema: str, min_sk_columns: int = 2) -> list[tuple[str, int]]:
    """Return (table_name, sk_count) pairs for tables/views in a schema that have
    >= min_sk_columns columns ending in '_sk', ranked by sk_count descending.

    The fact table has one _sk column per dimension it joins, so it accumulates
    the highest count.  Dimension tables may also have a small number of _sk
    columns (e.g. a manager FK), but fewer than the fact table overall.
    The caller should treat the first element (highest count) as the primary
    fact table candidate.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT c.table_name, COUNT(*) AS sk_count
            FROM information_schema.columns c
            JOIN information_schema.tables t
              ON t.table_schema = c.table_schema
             AND t.table_name   = c.table_name
             AND t.table_type  IN ('BASE TABLE', 'VIEW')
            WHERE c.table_schema = %s
              AND c.column_name  LIKE '%%_sk'
            GROUP BY c.table_name
            HAVING COUNT(*) >= %s
            ORDER BY sk_count DESC, c.table_name
            """,
            (schema, min_sk_columns),
        )
        return [(row[0], row[1]) for row in cur.fetchall()]


def get_pk_columns(conn, schema: str, table: str) -> list[str]:
    """Return the columns that form the PRIMARY KEY constraint, in key order."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema    = kcu.table_schema
             AND tc.table_name      = kcu.table_name
            WHERE tc.constraint_type = 'PRIMARY KEY'
              AND tc.table_schema = %s
              AND tc.table_name   = %s
            ORDER BY kcu.ordinal_position
            """,
            (schema, table),
        )
        return [row[0] for row in cur.fetchall()]


def get_columns(conn, schema: str, table: str) -> list[str]:
    """Return all column names for a table/view in ordinal order."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
            ORDER BY ordinal_position
            """,
            (schema, table),
        )
        return [row[0] for row in cur.fetchall()]


def get_sk_columns(conn, schema: str, table: str) -> list[str]:
    """Return column names ending in '_sk', in ordinal order."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s AND column_name LIKE '%%_sk'
            ORDER BY ordinal_position
            """,
            (schema, table),
        )
        return [row[0] for row in cur.fetchall()]


def check_column_uniqueness(conn, schema: str, table: str, column: str) -> bool:
    """Return True if every value in column is distinct (functional PK test)."""
    with conn.cursor() as cur:
        cur.execute(
            f'SELECT COUNT(*) = COUNT(DISTINCT "{column}") FROM "{schema}"."{table}"'
        )
        return bool(cur.fetchone()[0])


def column_exists(conn, schema: str, table: str, column: str) -> bool:
    """Return True if the column exists in the table/view."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = %s AND table_name = %s AND column_name = %s
            )
            """,
            (schema, table, column),
        )
        return bool(cur.fetchone()[0])
