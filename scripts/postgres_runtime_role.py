"""Generate provisioning SQL for a NEW role in a dedicated closed preview database."""
import re
from scripts.export_postgres import TABLES, identifier


def runtime_sql(schema, password):
    if not re.fullmatch(r'leafreef_[a-z0-9_]{1,50}', schema):
        raise ValueError('Use a dedicated Leaf reef schema')
    if not re.fullmatch(r'[a-f0-9]{64}', password):
        raise ValueError('Use a random 64-character hexadecimal runtime password')
    prefix = identifier(schema) + '.'
    statements = ['BEGIN;',
        "CREATE ROLE leafreef_app LOGIN PASSWORD '" + password + "' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;",
        'REVOKE ALL ON DATABASE leafreef_preview FROM PUBLIC;',
        'GRANT CONNECT ON DATABASE leafreef_preview TO leafreef_app;',
        'REVOKE ALL ON SCHEMA public FROM PUBLIC;',
        'REVOKE ALL ON SCHEMA ' + identifier(schema) + ' FROM PUBLIC;',
        'GRANT USAGE ON SCHEMA ' + identifier(schema) + ' TO leafreef_app;']
    for table in TABLES:
        permissions = 'SELECT, INSERT' if table in ('audit_log', 'order_events') else 'SELECT, INSERT, UPDATE'
        statements.append('GRANT ' + permissions + ' ON ' + prefix + identifier(table) + ' TO leafreef_app;')
    statements += ['GRANT USAGE ON ALL SEQUENCES IN SCHEMA ' + identifier(schema) + ' TO leafreef_app;', 'COMMIT;']
    return '\n'.join(statements) + '\n'
