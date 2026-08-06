from pathlib import Path
from app.db.migrations import discover

def test_migrations_are_ordered_and_unique():
    migrations=discover()
    assert [m.version for m in migrations] == sorted({m.version for m in migrations})
    assert len(migrations) >= 2

def test_all_owned_tables_are_namespaced():
    sql='\n'.join(m.path.read_text() for m in discover())
    created=[]
    for line in sql.splitlines():
        line=line.strip()
        if line.startswith('CREATE TABLE IF NOT EXISTS'):
            created.append(line.split()[5])
    assert created
    assert all(name.startswith('pi_v2_') for name in created)

def test_required_dependencies_declared():
    req=Path('requirements.txt').read_text()
    for dependency in ('psycopg','python-dotenv','httpx','Pillow'):
        assert dependency in req
