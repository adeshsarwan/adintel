from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path


MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"

@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    path: Path
    checksum: str

def discover() -> list[Migration]:
    result = []
    for path in sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql")):
        raw = path.read_bytes()
        version, name = path.stem.split("_", 1)
        result.append(Migration(version, name, path, hashlib.sha256(raw).hexdigest()))
    return result

def ensure_ledger(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS pi_v2_schema_migrations(
      version TEXT PRIMARY KEY, name TEXT NOT NULL, checksum TEXT NOT NULL, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())""")

def migrate() -> dict:
    from app.db.connection import connect
    applied = []
    with connect() as conn:
        ensure_ledger(conn)
        known = {r["version"]: r for r in conn.execute("SELECT version,name,checksum FROM pi_v2_schema_migrations")}
        for migration in discover():
            previous = known.get(migration.version)
            if previous:
                if previous["checksum"] != migration.checksum:
                    raise RuntimeError(f"Migration {migration.version} checksum changed after application")
                continue
            conn.execute(migration.path.read_text())
            conn.execute("INSERT INTO pi_v2_schema_migrations(version,name,checksum) VALUES(%s,%s,%s)",
                         (migration.version, migration.name, migration.checksum))
            applied.append(migration.version)
        conn.commit()
    return {"applied": applied, "count": len(applied)}

def status() -> list[dict]:
    from app.db.connection import connect
    with connect() as conn:
        ensure_ledger(conn)
        applied = {r["version"]: r for r in conn.execute("SELECT * FROM pi_v2_schema_migrations")}
        return [{"version": m.version, "name": m.name, "applied": m.version in applied, "checksum": m.checksum} for m in discover()]
