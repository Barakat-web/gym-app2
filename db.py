"""
db.py
SQLite helpers + initialization
"""

from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime

DB_FILE = Path(__file__).with_name("gym.db")


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def execute(sql: str, params: tuple = ()) -> int:
    with get_conn() as conn:
        cur = conn.execute(sql, params)
        return cur.lastrowid


def executemany(sql: str, seq_of_params: list[tuple]) -> None:
    with get_conn() as conn:
        conn.executemany(sql, seq_of_params)


def fetch_one(sql: str, params: tuple = ()):
    with get_conn() as conn:
        cur = conn.execute(sql, params)
        return cur.fetchone()


def fetch_all(sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    with get_conn() as conn:
        cur = conn.execute(sql, params)
        return cur.fetchall()


def _create_tables() -> None:
    execute(
        """
        CREATE TABLE IF NOT EXISTS admin_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )

    execute(
        """
        CREATE TABLE IF NOT EXISTS members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            national_id TEXT,
            join_date TEXT NOT NULL,
            plan_type TEXT NOT NULL,
            plan_price REAL NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('active','expired'))
        )
        """
    )

    execute(
        """
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            date TEXT NOT NULL,
            method TEXT NOT NULL CHECK(method IN ('cash','card','transfer')),
            notes TEXT,
            FOREIGN KEY(member_id) REFERENCES members(id) ON DELETE CASCADE
        )
        """
    )

    execute(
        """
        CREATE TABLE IF NOT EXISTS member_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL UNIQUE,
            phone TEXT NOT NULL UNIQUE,
            auth_mode TEXT NOT NULL DEFAULT 'phone_only' CHECK(auth_mode IN ('phone_only','pin')),
            pin_hash TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            FOREIGN KEY(member_id) REFERENCES members(id) ON DELETE CASCADE
        )
        """
    )

    execute(
        """
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )


def init_db(default_admin_hash: str) -> None:
    """
    Create tables + create default admin if not exists.
    """
    _create_tables()

    admin = fetch_one("SELECT id FROM admin_users LIMIT 1")
    if not admin:
        now = datetime.utcnow().isoformat(timespec="seconds")
        execute(
            "INSERT INTO admin_users(username, password_hash, created_at) VALUES(?,?,?)",
            ("admin", default_admin_hash, now),
        )
        execute(
            """
            INSERT INTO app_settings(key,value) VALUES('force_password_change','1')
            ON CONFLICT(key) DO UPDATE SET value='1'
            """
        )
    else:
        row = fetch_one("SELECT value FROM app_settings WHERE key='force_password_change'")
        if not row:
            execute(
                """
                INSERT INTO app_settings(key,value) VALUES('force_password_change','0')
                ON CONFLICT(key) DO UPDATE SET value='0'
                """
            )


def is_force_password_change() -> bool:
    row = fetch_one("SELECT value FROM app_settings WHERE key='force_password_change'")
    return bool(row and str(row["value"]) == "1")


def clear_force_password_change() -> None:
    execute(
        """
        INSERT INTO app_settings(key,value) VALUES('force_password_change','0')
        ON CONFLICT(key) DO UPDATE SET value='0'
        """
    )


def force_password_change_on() -> None:
    execute(
        """
        INSERT INTO app_settings(key,value) VALUES('force_password_change','1')
        ON CONFLICT(key) DO UPDATE SET value='1'
        """
    )


def db_path_str() -> str:
    return str(DB_FILE.resolve())
