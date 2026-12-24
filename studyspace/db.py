"""ბაზასთან კავშირი, ტრანზაქციები და სქემის შექმნა."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect(path):
    """ხსნის SQLite კავშირს გარე გასაღებების შემოწმებით და 10-წამიანი მოლოდინით."""
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_schema(conn):
    """ქმნის ყველა ცხრილს, ინდექსსა და ტრიგერს ცარიელ ბაზაში."""
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


@contextmanager
def transaction(conn):
    """ატომური ჩაწერა. BEGIN IMMEDIATE ჩამწერებს რიგში აყენებს ჯერ კიდევ შემოწმებამდე."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
