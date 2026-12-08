"""Server-side concurrency regressions for subscription offer saves."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Barrier, Event, Thread

from fastapi.testclient import TestClient

from app import config_documents, main as m, subscriptions
from test_postgres_orders import AUTH, native_only, pg_client, sqlite_client  # noqa: F401


URL = '/api/admin/subscription-offers'
PLAN = {'id':'weekly-box','name':'باقة الأسبوع','description':'خضار مجهزة حسب الباقة',
        'cadence':'weekly','deliveries':2,'price_halalas':10000,
        'delivery_included':False,'enabled':True}


def bodies(base):
    first = {**base['offers'], 'enabled': False, 'headline': 'نسخة أولى',
             'plans': [dict(PLAN, enabled=False)]}
    second = {**base['offers'], 'enabled': False, 'headline': 'نسخة ثانية',
              'plans': [dict(PLAN, enabled=False)]}
    return first, second


def simultaneous(revision, payloads):
    barrier = Barrier(2, timeout=10)
    def send(payload):
        client = TestClient(m.app, headers={'Origin': 'http://testserver'})
        try:
            barrier.wait()
            return client.put(URL, auth=AUTH, params={'revision': revision}, json=payload)
        finally:
            client.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(send, payloads))


def assert_single_winner(client, responses, revision):
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response for response in responses if response.status_code == 200)
    stored = client.get(URL, auth=AUTH).json()
    assert stored == winner.json()
    assert stored['revision'] != revision
    with m.db() as conn:
        assert conn.execute("SELECT count(*) FROM audit_log WHERE action=?",
                            ('subscription_offers_updated',)).fetchone()[0] == 1
        assert conn.execute('SELECT count(*) FROM orders').fetchone()[0] == 0
        assert conn.execute('SELECT count(*) FROM stock_reservations').fetchone()[0] == 0


def test_replace_items_rejects_stale_revision_sqlite(sqlite_client):
    key = 'test_revision_guard'
    with m.db() as conn:
        first = config_documents.read(conn, key)
        assert config_documents.replace_items(conn, key, [{'v': 1}], first['revision']) is True
    with m.db() as conn:
        assert config_documents.replace_items(conn, key, [{'v': 2}], first['revision']) is False
        assert config_documents.read(conn, key)['items'] == [{'v': 1}]
    with m.db() as conn:
        conn.execute('DELETE FROM config WHERE key=?', (key,))
    with m.db() as conn:
        assert config_documents.replace_items(conn, key, [{'v': 3}], sha256(b'[]').hexdigest()) is True
        assert config_documents.read(conn, key)['items'] == [{'v': 3}]


def test_subscription_save_opens_write_transaction(sqlite_client, monkeypatch):
    calls = []
    original_begin = m.database.begin_write
    def begin(conn):
        calls.append(conn)
        original_begin(conn)
    monkeypatch.setattr(m.database, 'begin_write', begin)
    base = sqlite_client.get(URL, auth=AUTH).json()
    first, _ = bodies(base)
    response = sqlite_client.put(URL, auth=AUTH, params={'revision': base['revision']}, json=first)
    assert response.status_code == 200, response.text
    assert len(calls) == 1


def test_concurrent_subscription_save_sqlite(sqlite_client, monkeypatch):
    base = sqlite_client.get(URL, auth=AUTH).json()
    original_read = subscriptions.read
    def slow_read(conn):
        document = original_read(conn)
        time.sleep(0.2)
        return document
    monkeypatch.setattr(subscriptions, 'read', slow_read)
    responses = simultaneous(base['revision'], bodies(base))
    assert_single_winner(sqlite_client, responses, base['revision'])


@native_only
def test_native_concurrent_subscription_save(pg_client):
    base = pg_client.get(URL, auth=AUTH).json()
    responses = simultaneous(base['revision'], bodies(base))
    assert_single_winner(pg_client, responses, base['revision'])


def native_connect(url, schema):
    import psycopg
    from psycopg.rows import dict_row
    conn = psycopg.connect(url, row_factory=dict_row, connect_timeout=5)
    conn.execute("SELECT set_config('search_path', %s, false)", ('"%s",pg_catalog' % schema,))
    conn.commit()
    return conn


def seed(key, raw):
    conn = native_connect(m.DATABASE_URL, m.PG_SCHEMA)
    try:
        conn.execute('DELETE FROM config WHERE key=%s', (key,))
        if raw is not None:
            conn.execute('INSERT INTO config(key,value) VALUES (%s,%s)', (key, raw))
        conn.commit()
    finally:
        conn.close()


@native_only
def test_native_replace_items_conditional_without_advisory_lock(pg_client):
    from app.database import PostgresConnection
    key = 'test_revision_guard_conditional'
    seed(key, json.dumps([{'v': 0}], separators=(',', ':')))
    a = native_connect(m.DATABASE_URL, m.PG_SCHEMA)
    b = native_connect(m.DATABASE_URL, m.PG_SCHEMA)
    try:
        revision = config_documents.read(PostgresConnection(a), key)['revision']
        assert config_documents.replace_items(PostgresConnection(b), key, [{'v': 1}], revision) is True
        b.commit()
        assert config_documents.replace_items(PostgresConnection(a), key, [{'v': 2}], revision) is False
        a.commit()
        assert config_documents.read(PostgresConnection(a), key)['items'] == [{'v': 1}]
    finally:
        a.close()
        b.close()


@native_only
def test_native_replace_items_creates_missing_row_once(pg_client):
    from app.database import PostgresConnection
    key = 'test_revision_guard_missing'
    seed(key, None)
    empty = sha256(b'[]').hexdigest()
    barrier = Barrier(2, timeout=10)
    def attempt(number):
        conn = native_connect(m.DATABASE_URL, m.PG_SCHEMA)
        try:
            barrier.wait()
            written = config_documents.replace_items(PostgresConnection(conn), key, [{'n': number}], empty)
            conn.commit()
            return written
        finally:
            conn.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, (1, 2)))
    assert sorted(results) == [False, True]
    reader = native_connect(m.DATABASE_URL, m.PG_SCHEMA)
    try:
        assert len(config_documents.read(PostgresConnection(reader), key)['items']) == 1
    finally:
        reader.close()


@native_only
def test_native_replace_items_rejects_after_waiting_writer(pg_client):
    from app.database import PostgresConnection
    key = 'test_revision_guard_waiting'
    seed(key, json.dumps([{'v': 0}], separators=(',', ':')))
    reader = native_connect(m.DATABASE_URL, m.PG_SCHEMA)
    try:
        revision = config_documents.read(PostgresConnection(reader), key)['revision']
    finally:
        reader.close()
    ready, release, outcome = Event(), Event(), {}
    def writer():
        conn = native_connect(m.DATABASE_URL, m.PG_SCHEMA)
        try:
            conn.execute('UPDATE config SET value=%s WHERE key=%s',
                         (json.dumps([{'v': 9}], separators=(',', ':')), key))
            ready.set()
            assert release.wait(10)
            conn.commit()
        finally:
            conn.close()
    def contender():
        assert ready.wait(10)
        conn = native_connect(m.DATABASE_URL, m.PG_SCHEMA)
        try:
            outcome['written'] = config_documents.replace_items(
                PostgresConnection(conn), key, [{'v': 10}], revision)
            conn.commit()
        finally:
            conn.close()
    holder = Thread(target=writer)
    holder.start()
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(contender)
            time.sleep(0.3)
            release.set()
            pending.result(timeout=10)
    finally:
        release.set()
        holder.join(timeout=10)
    assert outcome['written'] is False
    reader = native_connect(m.DATABASE_URL, m.PG_SCHEMA)
    try:
        assert config_documents.read(PostgresConnection(reader), key)['items'] == [{'v': 9}]
    finally:
        reader.close()
