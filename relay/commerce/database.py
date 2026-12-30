"""The same transaction boundary for the portable demo and a PostgreSQL store."""

import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from relay.local_storage import database_path

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS verification_codes(account TEXT PRIMARY KEY,value TEXT,expires DOUBLE PRECISION,remaining INTEGER)",
    "CREATE TABLE IF NOT EXISTS customers(id TEXT PRIMARY KEY, detail TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS stock(sku TEXT PRIMARY KEY, qty INTEGER CHECK(qty>=0))",
    "CREATE TABLE IF NOT EXISTS sales(id TEXT PRIMARY KEY, customer TEXT, state TEXT, detail TEXT, ts DOUBLE PRECISION)",
    "CREATE INDEX IF NOT EXISTS sales_by_customer ON sales(customer,state)",
    "CREATE INDEX IF NOT EXISTS sales_by_state ON sales(state,ts)",
    "CREATE TABLE IF NOT EXISTS payments(sale TEXT PRIMARY KEY, amount INTEGER, receipt TEXT UNIQUE)",
    "CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, sale TEXT, kind TEXT, detail TEXT, ts DOUBLE PRECISION)",
    "CREATE INDEX IF NOT EXISTS audit_by_sale ON audit(sale,id)",
    "CREATE TABLE IF NOT EXISTS traces(id TEXT PRIMARY KEY, customer TEXT, detail TEXT, ts DOUBLE PRECISION)",
    "CREATE TABLE IF NOT EXISTS quotes(sale TEXT, revision INTEGER, detail TEXT, PRIMARY KEY(sale,revision))",
    "CREATE TABLE IF NOT EXISTS approvals(sale TEXT, revision INTEGER, actor TEXT, verification TEXT, decision TEXT, ts DOUBLE PRECISION, PRIMARY KEY(sale,revision))",
    "CREATE TABLE IF NOT EXISTS customer_verifications(id TEXT PRIMARY KEY, actor TEXT, account TEXT, version INTEGER, expires DOUBLE PRECISION)",
    "CREATE TABLE IF NOT EXISTS inventory_reservations(sale TEXT, sku TEXT, qty INTEGER, state TEXT, PRIMARY KEY(sale,sku))",
    "CREATE TABLE IF NOT EXISTS provider_results(ref TEXT PRIMARY KEY, request TEXT, response TEXT)",
    "CREATE TABLE IF NOT EXISTS outbox_events(id INTEGER PRIMARY KEY, sale TEXT, kind TEXT, ts DOUBLE PRECISION)",
    "CREATE TABLE IF NOT EXISTS outbox_published(id INTEGER PRIMARY KEY, published_at DOUBLE PRECISION)",
    "CREATE TABLE IF NOT EXISTS tool_calls(run TEXT, ordinal INTEGER, tool TEXT, elapsed INTEGER, PRIMARY KEY(run,ordinal))",
)


class Postgres:
    """Adapt the shared SQL statements to psycopg's parameter placeholders."""
    def __init__(self, db):
        self.db = db

    def execute(self, sql, params=()):
        return self.db.execute(sql.replace("?", "%s"), params)


class Database:
    def __init__(self, path=None, *, dsn=None, store_id=None):
        self.dsn = dsn or (os.getenv("RELAY_POSTGRES_DSN") if path is None else None)
        self.store_id = store_id or os.getenv("RELAY_STORE_ID", "014")
        if not re.fullmatch(r"[a-z0-9_]{1,32}", self.store_id):
            raise ValueError("Invalid store ID")
        configured = path or os.getenv("RELAY_DB")
        self.path = None
        if not self.dsn:
            self.path = Path(configured) if configured else database_path("relay.sqlite3")
        self.schema = "relay_" + self.store_id
        with self.tx(initialize=True) as con:
            for sql in SCHEMA:
                if self.dsn:
                    sql = sql.replace("id INTEGER PRIMARY KEY", "id BIGSERIAL PRIMARY KEY")
                con.execute(sql)
            if not con.execute("SELECT count(*) FROM customers").fetchone()[0]:
                self.seed(con)

    def check_ready(self):
        with self.tx(False) as con:
            con.execute("SELECT id, detail FROM sales LIMIT 0")

    @contextmanager
    def tx(self, write=True, *, initialize=False):
        """Provide a consistent read snapshot or serialize a write for this store."""
        if self.dsn:
            import psycopg
            from psycopg import sql

            with psycopg.connect(self.dsn, connect_timeout=5) as db:
                # Serialize transitions for this store, including startup and concurrent retries.
                if write:
                    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (self.schema,))
                else:
                    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                schema = sql.Identifier(self.schema)
                if initialize:
                    db.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(schema))
                db.execute(sql.SQL("SET LOCAL search_path TO {}").format(schema))
                yield Postgres(db)
            return
        con = sqlite3.connect(self.path, timeout=15)
        try:
            if not write:
                con.execute("PRAGMA query_only=ON")
            with con:
                con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield con
        finally:
            con.close()
