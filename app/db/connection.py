from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator

import psycopg
from dotenv import load_dotenv
from psycopg import Connection
from psycopg.rows import dict_row

load_dotenv()

def database_url() -> str:
    value = os.getenv("DATABASE_URL")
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
