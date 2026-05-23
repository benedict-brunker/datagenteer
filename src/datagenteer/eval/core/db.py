from contextlib import contextmanager
from typing import Optional
import psycopg2
from psycopg2 import sql as psql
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


def get_relation_types(conn, schema: str, names: list[str]) -> dict[str, str]:
    """Return {relation_name: table_type} for the given names in a schema.

    table_type is 'BASE TABLE' or 'VIEW'. Names absent from the schema are
    omitted from the result.
    """
    if not names:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_name, table_type
            FROM information_schema.tables
            WHERE table_schema = %s
              AND table_name = ANY(%s)
            """,
            (schema, names),
        )
        return {row[0]: row[1] for row in cur.fetchall()}


def get_column_types(conn, schema: str, table: str) -> dict[str, str]:
    """Return {column_name: data_type} for all columns in a table/view."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
            ORDER BY ordinal_position
            """,
            (schema, table),
        )
        return {row[0]: row[1] for row in cur.fetchall()}


def column_unique_nonnull(conn, schema: str, table: str, column: str) -> bool:
    """Return True if all non-null values in column are distinct."""
    q = psql.SQL(
        "SELECT COUNT(*) = COUNT(DISTINCT {col}) FROM {sch}.{tbl} WHERE {col} IS NOT NULL"
    ).format(
        col=psql.Identifier(column),
        sch=psql.Identifier(schema),
        tbl=psql.Identifier(table),
    )
    with conn.cursor() as cur:
        cur.execute(q)
        return bool(cur.fetchone()[0])


def referential_integrity_pct(
    conn,
    src_schema: str, src_table: str, src_col: str,
    tgt_schema: str, tgt_table: str, tgt_col: str,
) -> Optional[float]:
    """Return % of distinct non-null source column values that appear in target column.

    Uses a LEFT JOIN rather than a correlated EXISTS so the planner can choose a
    hash join.  COUNT DISTINCT on src.val handles fanout when tgt_col is non-unique.
    """
    q = psql.SQL("""
        SELECT
            COUNT(DISTINCT src.val) AS total,
            COUNT(DISTINCT src.val) FILTER (WHERE tgt.{tgt_c} IS NOT NULL) AS matched
        FROM (
            SELECT DISTINCT {src_c} AS val
            FROM {src_sch}.{src_tbl}
            WHERE {src_c} IS NOT NULL
        ) src
        LEFT JOIN {tgt_sch}.{tgt_tbl} tgt ON tgt.{tgt_c} = src.val
    """).format(
        src_sch=psql.Identifier(src_schema),
        src_tbl=psql.Identifier(src_table),
        src_c=psql.Identifier(src_col),
        tgt_sch=psql.Identifier(tgt_schema),
        tgt_tbl=psql.Identifier(tgt_table),
        tgt_c=psql.Identifier(tgt_col),
    )
    with conn.cursor() as cur:
        cur.execute(q)
        total, matched = cur.fetchone()
        if not total:
            return None
        return 100.0 * float(matched) / float(total)


def join_row_delta(
    conn,
    src_schema: str, src_table: str, src_col: str,
    tgt_schema: str, tgt_table: str, tgt_col: str,
) -> Optional[int]:
    """Return (inner join row count) - (source row count).

    0:  each source row joined to exactly one target row
    <0: unmatched source rows (referential integrity gap)
    >0: fanout — source rows matched multiple target rows (target col not unique)
    """
    q = psql.SQL("""
        SELECT
            (SELECT COUNT(*) FROM {src_sch}.{src_tbl} s
             INNER JOIN {tgt_sch}.{tgt_tbl} t ON s.{src_c} = t.{tgt_c})
            -
            (SELECT COUNT(*) FROM {src_sch}.{src_tbl})
    """).format(
        src_sch=psql.Identifier(src_schema),
        src_tbl=psql.Identifier(src_table),
        src_c=psql.Identifier(src_col),
        tgt_sch=psql.Identifier(tgt_schema),
        tgt_tbl=psql.Identifier(tgt_table),
        tgt_c=psql.Identifier(tgt_col),
    )
    with conn.cursor() as cur:
        cur.execute(q)
        row = cur.fetchone()
        return int(row[0]) if row[0] is not None else None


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
