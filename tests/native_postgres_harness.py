"""Opt-in disposable native PostgreSQL tests. Never connect to a production DB."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
from urllib.parse import parse_qsl, urlsplit

def validate_test_url(url):
    try:
        if any(ord(char)<32 or ord(char)==127 for char in url):
            raise ValueError('Control characters are forbidden')
        parsed=urlsplit(url)
        valid=(parsed.scheme in ('postgres','postgresql') and parsed.hostname in ('localhost','127.0.0.1','::1')
               and parsed.username and not parsed.fragment
               and (parsed.port is None or 1<=parsed.port<=65535)
               and re.fullmatch(r'/leafreef_test_[a-z0-9_]{1,40}',parsed.path))
        pairs=parse_qsl(parsed.query,strict_parsing=True)
        valid=valid and len(pairs)<=1 and all(k=='sslmode' and v in ('disable','require','verify-full') for k,v in pairs)
    except (ValueError,TypeError):valid=False
    if not valid:
        raise ValueError('Use a loopback URL for a dedicated leafreef_test_ database; connection overrides are forbidden')
    return parsed.path[1:]


@contextmanager
def native_database(sql, schema):
    if not re.fullmatch(r'leafreef_qa_[a-f0-9]{32}',schema):
        raise ValueError('Use a new random leafreef_qa_ test schema')
    url=os.environ.get('LEAFREEF_NATIVE_PG_TEST_URL','')
    if not url:raise RuntimeError('Explicit native qualification requires LEAFREEF_NATIVE_PG_TEST_URL')
    name=validate_test_url(url)
    import psycopg
    from psycopg.sql import SQL, Identifier
    # Import only the generated synthetic export. No settings are read from .env.
    created=False
    with psycopg.connect(url,autocommit=True,connect_timeout=5) as control:
        control.execute("SET lock_timeout='5s'")
        control.execute("SET statement_timeout='30s'")
        if control.execute('SELECT current_database()').fetchone()[0]!=name:
            raise RuntimeError('Native test database identity mismatch')
        version=control.execute('SELECT version()').fetchone()[0].lower()
        if any(marker in version for marker in ('pglite','wasm','emscripten')):
            raise RuntimeError('Native qualification requires a standalone PostgreSQL server')
        if control.execute('SELECT 1 FROM pg_namespace WHERE nspname=%s',(schema,)).fetchone():
            raise RuntimeError('Test schema already exists; refusing to import or clean it')
        try:
            control.execute(Path(sql).read_text())
            created=True
            yield url
        finally:
            # An interrupted import must not leave an aborted transaction open.
            control.execute('ROLLBACK')
            if created:
                control.execute(SQL('DROP SCHEMA {} CASCADE').format(Identifier(schema)))
