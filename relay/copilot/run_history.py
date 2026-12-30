"""Copilot-owned run history, separate from the Commerce ledger."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from relay.commerce.catalog import read_record


class CopilotRunHistory:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runs(
                    store TEXT NOT NULL, id TEXT NOT NULL, account TEXT NOT NULL,
                    actor TEXT NOT NULL, created REAL NOT NULL, detail TEXT NOT NULL,
                    PRIMARY KEY (store, id)
                );
                CREATE INDEX IF NOT EXISTS runs_in_scope ON runs(store, actor, account, created DESC);
            """)

    def connect(self):
        return sqlite3.connect(self.path, timeout=2)

    def check_ready(self):
        with closing(self.connect()) as db:
            db.execute("SELECT store, id, detail FROM runs LIMIT 0")

    def scoped(self, scope):
        return ScopedRunHistory(self, scope)


class ScopedRunHistory:
    """Bind reads and writes to the store, staff actor and account for one request."""

    def __init__(self, history, scope):
        self.history = history
        self.scope = scope

    def record_copilot_run(self, record):
        with closing(self.history.connect()) as db, db:
            db.execute(
                "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?)",
                (self.scope.store, record["id"], self.scope.account, self.scope.actor,
                 record["time"], json.dumps(record)),
            )

    def find_copilot_run(self, account, run):
        if account != self.scope.account:
            return None
        with closing(self.history.connect()) as db:
            row = db.execute(
                "SELECT detail FROM runs WHERE store=? AND actor=? AND account=? AND id=?",
                (self.scope.store, self.scope.actor, account, run),
            ).fetchone()
        return read_record(row[0]) if row else None

    def recent(self):
        with closing(self.history.connect()) as db:
            return [
                read_record(row[0])
                for row in db.execute(
                    "SELECT detail FROM runs WHERE store=? AND actor=? AND account=? "
                    "ORDER BY created DESC LIMIT 40",
                    (self.scope.store, self.scope.actor, self.scope.account),
                )
            ]
