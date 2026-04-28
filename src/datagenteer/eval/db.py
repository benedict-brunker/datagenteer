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
