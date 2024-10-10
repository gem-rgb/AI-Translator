"""Database manager for Postgres/SQLite context memory fallback."""

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

from config import CONFIG_DIR, config

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Synchronous database manager supporting Postgres and falling back to SQLite."""

    def __init__(self):
        self._enabled = False
        self._conn = None
        self._is_postgres = False
        
        self._db_url = config.get("database_url", "")
        self._sqlite_path = Path(CONFIG_DIR) / "context.db"
        
        self.connect()

    def connect(self):
        if self._db_url.startswith("postgres"):
            try:
                import psycopg2
                self._conn = psycopg2.connect(self._db_url)
                self._is_postgres = True
                self._enabled = True
                logger.info("Connected to Postgres at %s", self._db_url)
            except ImportError:
                logger.warning("psycopg2 not installed, falling back to SQLite.")
                self._fallback_to_sqlite()
            except Exception as exc:
                logger.warning("Postgres connection failed, falling back to SQLite: %s", exc)
                self._fallback_to_sqlite()
        else:
            self._fallback_to_sqlite()

        if self._enabled:
            self._init_schema()

    def _fallback_to_sqlite(self):
        try:
            self._sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self._sqlite_path), check_same_thread=False)
            self._is_postgres = False
            self._enabled = True
            logger.info("Connected to SQLite context database.")
        except Exception as exc:
            logger.error("SQLite fallback failed: %s", exc)
            self._enabled = False

    def _init_schema(self):
        if not self._enabled or not self._conn:
            return
            
        cursor = self._conn.cursor()
        try:
            if self._is_postgres:
                cursor.execute(
                    "CREATE TABLE IF NOT EXISTS chat_contexts (chat_id TEXT PRIMARY KEY, payload JSONB)"
                )
            else:
                cursor.execute(
                    "CREATE TABLE IF NOT EXISTS chat_contexts (chat_id TEXT PRIMARY KEY, payload TEXT)"
                )
            self._conn.commit()
        except Exception as exc:
            logger.error("Failed to initialize database schema: %s", exc)
            self._conn.rollback()
        finally:
            cursor.close()

    def get_all_contexts(self) -> dict[str, dict[str, Any]]:
        """Retrieve all contexts from the database."""
        if not self._enabled or not self._conn:
            return {}

        cursor = self._conn.cursor()
        try:
            cursor.execute("SELECT chat_id, payload FROM chat_contexts")
            rows = cursor.fetchall()
            results = {}
            for chat_id, payload in rows:
                if isinstance(payload, str):
                    try:
                        results[chat_id] = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                else:
                    results[chat_id] = payload
            return results
        except Exception as exc:
            logger.error("Failed to get all contexts from DB: %s", exc)
            return {}
        finally:
            cursor.close()

    def upsert_context(self, chat_id: str, payload: dict[str, Any]):
        """Insert or update a context payload."""
        if not self._enabled or not self._conn:
            return

        cursor = self._conn.cursor()
        try:
            payload_str = json.dumps(payload, ensure_ascii=False)
            if self._is_postgres:
                cursor.execute(
                    "INSERT INTO chat_contexts (chat_id, payload) VALUES (%s, %s) "
                    "ON CONFLICT (chat_id) DO UPDATE SET payload = EXCLUDED.payload",
                    (chat_id, payload_str)
                )
            else:
                cursor.execute(
                    "INSERT OR REPLACE INTO chat_contexts (chat_id, payload) VALUES (?, ?)",
                    (chat_id, payload_str)
                )
            self._conn.commit()
        except Exception as exc:
            logger.error("Failed to upsert context into DB: %s", exc)
            self._conn.rollback()
        finally:
            cursor.close()

db_manager = DatabaseManager()
