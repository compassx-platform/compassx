from __future__ import annotations

from app.catalog.managed_postgres.names import assert_database_allowed, normalize_name
from app.catalog.managed_postgres.sql import ColumnSpec, create_table_statements
from app.config import settings


class PlatformExecutor:
    def connect(self, database: str):
        import psycopg2

        conn = psycopg2.connect(
            host=settings.PG_HOST,
            port=settings.PG_PORT,
            user=settings.PG_USER,
            password=settings.PG_PASSWORD,
            dbname=database,
            connect_timeout=5,
        )
        conn.autocommit = True
        return conn

    def scalar(self, database: str, sql: str, params=None):
        conn = self.connect(database)
        try:
            cur = conn.cursor()
            cur.execute(sql, params)
            row = cur.fetchone()
            return None if row is None else row[0]
        finally:
            conn.close()

    def execute(self, database: str, sql: str, params=None) -> None:
        conn = self.connect(database)
        try:
            cur = conn.cursor()
            cur.execute(sql, params)
        finally:
            conn.close()

    def query(self, database: str, sql: str, params=None) -> list[dict]:
        import psycopg2.extras

        conn = self.connect(database)
        try:
            cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cur.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()


class ManagedPostgres:
    def __init__(self, executor=None, account_db: str | None = None, system_db: str | None = None):
        self.executor = executor or PlatformExecutor()
        self.account_db = settings.SYSTEM_DB_NAME if account_db is None else account_db
        self.system_db = settings.DATA_DB_NAME if system_db is None else system_db

    def create_database(self, name: str) -> None:
        assert_database_allowed(name, self.account_db, self.system_db)
        exists = self.executor.scalar(
            "postgres",
            "SELECT 1 FROM pg_database WHERE datname = %s",
            (name,),
        )
        if exists:
            raise ValueError(f"Database '{name}' already exists.")
        self.executor.execute("postgres", f'CREATE DATABASE "{name}"')
        try:
            self.executor.execute(name, "CREATE EXTENSION IF NOT EXISTS vector")
        except Exception as exc:
            try:
                self.executor.execute("postgres", f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            except Exception:
                pass
            raise ValueError(str(exc)) from exc

    def drop_database(self, name: str) -> None:
        database = normalize_name(name)
        assert_database_allowed(database, self.account_db, self.system_db)
        try:
            self.executor.execute("postgres", f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)')
        except Exception as exc:
            raise ValueError(str(exc)) from exc

    def create_schema(self, database: str, schema: str) -> str:
        schema_name = normalize_name(schema)
        try:
            self.executor.execute(database, f'CREATE SCHEMA "{schema_name}"')
        except Exception as exc:
            raise ValueError(str(exc)) from exc
        return schema_name

    def drop_schema(self, database: str, schema: str) -> None:
        schema_name = normalize_name(schema)
        try:
            self.executor.execute(database, f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE')
        except Exception as exc:
            raise ValueError(str(exc)) from exc

    def apply_table(self, database: str, schema: str, table: str, columns: list[ColumnSpec]) -> str:
        schema_name = normalize_name(schema)
        table_name = normalize_name(table)
        statements = create_table_statements(schema_name, table_name, columns)
        try:
            for sql in statements:
                self.executor.execute(database, sql)
        except Exception as exc:
            try:
                self.executor.execute(database, f'DROP TABLE IF EXISTS "{schema_name}"."{table_name}"')
            except Exception:
                pass
            raise ValueError(str(exc)) from exc
        return table_name

    def drop_table(self, database: str, schema: str, table: str) -> None:
        schema_name = normalize_name(schema)
        table_name = normalize_name(table)
        try:
            self.executor.execute(database, f'DROP TABLE IF EXISTS "{schema_name}"."{table_name}"')
        except Exception as exc:
            raise ValueError(str(exc)) from exc

    def sample(self, database: str, schema: str, table: str, limit: int) -> list[dict]:
        schema_name = normalize_name(schema)
        table_name = normalize_name(table)
        try:
            return self.executor.query(
                database,
                f'SELECT * FROM "{schema_name}"."{table_name}" LIMIT %s',
                (limit,),
            )
        except Exception as exc:
            raise ValueError(str(exc)) from exc


def ensure_file_upload_allowed(catalog_type: str | None) -> None:
    if catalog_type == "managed_postgres":
        raise ValueError("File upload is not available for a managed Postgres catalog.")
