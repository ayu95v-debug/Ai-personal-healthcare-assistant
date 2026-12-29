"""Database adapter for Carepath.

Uses Supabase PostgreSQL when DATABASE_URL is configured. Local development
continues to use SQLite. Vercel is configured to fail clearly rather than
silently falling back to its ephemeral filesystem.
"""
from __future__ import annotations

import re
import os
import sqlite3
from pathlib import Path
from typing import Any

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # Local SQLite development can run before PG dependencies are installed.
    psycopg = None
    dict_row = None

DB_INTEGRITY_ERRORS = (sqlite3.IntegrityError,) + (
    (psycopg.IntegrityError,) if psycopg is not None else ()
)

_AUTO_ID_TABLES = {
    "platform_users",
    "patient_invites",
    "patient_medications",
    "patient_vitals",
    "patient_alerts",
    "patient_messages",
    "medications",
    "dose_logs",
    "vitals",
}


def _postgres_ddl(script: str) -> str:
    """Translate the small SQLite DDL subset used by Carepath to PostgreSQL."""
    script = re.sub(
        r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b",
        "BIGSERIAL PRIMARY KEY",
        script,
        flags=re.IGNORECASE,
    )
    script = re.sub(
        r"\bINTEGER\s+PRIMARY\s+KEY\b",
        "BIGINT PRIMARY KEY",
        script,
        flags=re.IGNORECASE,
    )
    script = re.sub(r"\bINTEGER\b", "BIGINT", script, flags=re.IGNORECASE)
    script = re.sub(r"\bAUTOINCREMENT\b", "", script, flags=re.IGNORECASE)
    return script


def _postgres_sql(sql: str) -> str:
    sql = re.sub(r"\bCOLLATE\s+NOCASE\b", "", sql, flags=re.IGNORECASE)
    # The SQL statements in the current persistence modules use ? only as
    # parameter markers, so this conversion is safe for those statements.
    return sql.replace("?", "%s")


class CompatibleCursor:
    def __init__(self, cursor: Any, *, postgres_returning_id: bool = False):
        self._cursor = cursor
        self._postgres_returning_id = postgres_returning_id
        self._prefetched_row: Any = None
        self._has_prefetched_row = False
        self._lastrowid = None if postgres_returning_id else getattr(cursor, "lastrowid", None)

    @property
    def lastrowid(self):
        if self._postgres_returning_id and self._lastrowid is None:
            row = self._cursor.fetchone()
            self._prefetched_row = row
            self._has_prefetched_row = row is not None
            if row is not None:
                self._lastrowid = row["id"]
        return self._lastrowid

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    def fetchone(self):
        if self._has_prefetched_row:
            self._has_prefetched_row = False
            row, self._prefetched_row = self._prefetched_row, None
            return row
        return self._cursor.fetchone()

    def fetchall(self):
        if self._has_prefetched_row:
            first = self.fetchone()
            return [first, *self._cursor.fetchall()]
        return self._cursor.fetchall()


class CompatibleConnection:
    def __init__(self, raw_connection: Any, *, is_postgres: bool):
        self._raw = raw_connection
        self._is_postgres = is_postgres

    def execute(self, sql: str, params=()):
        if not self._is_postgres:
            return CompatibleCursor(self._raw.execute(sql, params or ()))

        statement = _postgres_sql(sql.strip())
        match = re.match(r"INSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)", statement, re.IGNORECASE)
        returning_id = False
        if match and match.group(1).lower() in _AUTO_ID_TABLES and not re.search(
            r"\bRETURNING\b", statement, re.IGNORECASE
        ):
            statement = statement.rstrip().rstrip(";") + " RETURNING id"
            returning_id = True

        cursor = self._raw.cursor()
        cursor.execute(statement, params or ())
        return CompatibleCursor(cursor, postgres_returning_id=returning_id)

    def executescript(self, script: str) -> None:
        if not self._is_postgres:
            self._raw.executescript(script)
            return
        translated = _postgres_ddl(script)
        for statement in translated.split(";"):
            statement = statement.strip()
            if statement:
                self._raw.execute(statement)

    def commit(self) -> None:
        self._raw.commit()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return self._raw.__exit__(exc_type, exc_value, traceback)
        finally:
            if not self._is_postgres:
                self._raw.close()


def connect_database(local_path: str | Path) -> CompatibleConnection:
    """Open persistent PostgreSQL when configured; otherwise use local SQLite."""
    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url:
        if psycopg is None:
            raise RuntimeError("Install psycopg[binary] to use DATABASE_URL PostgreSQL storage.")
        # Some providers still emit postgres:// URLs; psycopg accepts
        # postgresql:// as the canonical scheme.
        if database_url.startswith("postgres://"):
            database_url = "postgresql://" + database_url[len("postgres://"):]
        raw = psycopg.connect(
            database_url,
            row_factory=dict_row,
            connect_timeout=10,
            prepare_threshold=None,  # Required by Supabase shared transaction pooler.
            sslmode="require",
        )
        return CompatibleConnection(raw, is_postgres=True)

    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV"):
        raise RuntimeError(
            "DATABASE_URL is required on Vercel. Configure it with your Supabase PostgreSQL connection string."
        )

    path = Path(local_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = sqlite3.connect(str(path), timeout=10)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON")
    return CompatibleConnection(raw, is_postgres=False)
