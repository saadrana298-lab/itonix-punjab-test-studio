"""Apply additive schema migrations to the explicitly configured DATABASE_URL."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from punjab_test_studio.web.database import CURRENT_SCHEMA_VERSION, Database, migrate

if not os.environ.get('DATABASE_URL'):
    raise SystemExit('DATABASE_URL is required; no default database is modified.')
connection = Database({'DATABASE_URL': os.environ['DATABASE_URL']})
try:
    migrate(connection)
    print(f'Schema version {CURRENT_SCHEMA_VERSION} applied successfully.')
finally:
    connection.close()
