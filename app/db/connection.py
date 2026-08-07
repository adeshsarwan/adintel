from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg import Connection
from psycopg.rows import dict_row

from app.config import env

def database_url() -> str:
    value = env("DATABASE_URL")
    if not value:
        raise RuntimeError("DATABASE_URL is missing; copy .env.example to .env")
    return value

@contextmanager
def connect(*, autocommit: bool = False) -> Iterator[Connection]:
    conn = psycopg.connect(database_url(), row_factory=dict_row, autocommit=autocommit)
    try:
        yield conn
    finally:
        conn.close()
