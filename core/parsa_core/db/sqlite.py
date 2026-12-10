"""Lightweight SQLite database manager for PARSA AI Core."""

import sqlite3
from pathlib import Path


class SQLiteDatabase:
    """Manages SQLite connections and core schema initialization."""

    def __init__(self, db_path: str | Path = "parsa_ai.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def connect(self) -> sqlite3.Connection:
        """Open a SQLite connection with row access by column name."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pack_editions (
                    pack_id TEXT PRIMARY KEY,
                    edition TEXT NOT NULL CHECK(edition IN ('free', 'pro')),
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.commit()
