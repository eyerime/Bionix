"""One-shot Supabase setup: verify connection, clear old hand-made tables, run migrate.

Usage:  python setup_supabase.py          (aborts if the old tables contain data)
        python setup_supabase.py --force  (drops them anyway)
"""
import os
import sys

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'bionix_reader.settings')
django.setup()

from django.core.management import call_command
from django.db import connection

FORCE = '--force' in sys.argv

if connection.vendor != 'postgresql':
    sys.exit('Still on SQLite - the .env file is missing or has no DB_HOST. Nothing was changed.')

s = connection.settings_dict
print(f"Connected to {s['HOST']} as {s['USER']} (db: {s['NAME']})")

tables = connection.introspection.table_names()
print(f'{len(tables)} existing tables in Supabase public schema.')

# Safety check: refuse to wipe tables that hold real data.
SYSTEM = ('django_', 'auth_permission', 'auth_group')
with connection.cursor() as cur:
    filled = []
    for t in tables:
        cur.execute(f'SELECT COUNT(*) FROM "{t}"')
        n = cur.fetchone()[0]
        if n and not t.startswith(SYSTEM):
            filled.append((t, n))
if filled and not FORCE:
    print('\nThese tables contain data, so nothing was dropped:')
    for t, n in filled:
        print(f'  {t}: {n} rows')
    sys.exit('Re-run with --force if you really want to wipe them.')

with connection.cursor() as cur:
    for t in tables:
        cur.execute(f'DROP TABLE IF EXISTS "{t}" CASCADE')
print('Old tables dropped.\n')

call_command('migrate', verbosity=1)

print('\nTables now in Supabase:')
for t in sorted(connection.introspection.table_names()):
    print(' ', t)
print('\nDone. Now run: python manage.py runserver  (register a NEW user, upload docs)')
