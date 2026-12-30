"""Cut a disposable loopback PostgreSQL TCP stream at real COMMIT boundaries."""
from contextlib import suppress
from functools import partial
import os
import socket
import struct
from threading import Event, Lock, Thread
from urllib.parse import urlsplit, urlunsplit

import pytest

from app import database as d, main as m
from native_postgres_harness import validate_test_url
from test_postgres_orders import pg_client, sqlite_client
from test_checkout import enable
import test_product_options as products


def exact(sock, size):
    parts = bytearray()
    while len(parts) < size:
        part = sock.recv(size - len(parts))
        if not part:
            raise EOFError
        parts.extend(part)
    return bytes(parts)


def frame(sock):
    header = exact(sock, 5)
    size = struct.unpack('!I', header[1:])[0]
    if not 4 <= size <= 8 * 1024 * 1024:
        raise ValueError('Invalid test protocol frame size')
    return header, exact(sock, size - 4)


class CommitDisconnect:
    """Sequential connections, no TLS, no payload logs; never a production proxy.

    Checkout opens more than one connection (the read-only reservation-expiry
    sweep ends in ROLLBACK on its own connection before the order-creation
    transaction), so the proxy accepts connections until it cuts the first
    COMMIT seen on any of them. Connections that end without a COMMIT pass
    through untouched.
    """
    def __init__(self, url, mode):
        validate_test_url(url)
        self.target = urlsplit(url)
        if self.target.query != 'sslmode=disable' or mode not in ('before_commit', 'after_commit'):
            raise ValueError('Use an explicit plaintext loopback test URL and known fault mode')
        self.mode = mode
        self.seen = Event()
        self.committed = Event()
        self.finished = Event()
        self.errors = []
        self._lock = Lock()
        self._streams = set()
        self._threads = []
        self._closing = False

    def _register(self, *streams):
        with self._lock:
            self._streams.update(streams)

    def _close(self, *streams):
        for stream in streams:
            if stream:
                with suppress(OSError):
                    stream.shutdown(socket.SHUT_RDWR)
                stream.close()

    def _claim_commit(self, state):
        # Only the first COMMIT across all connections is the fault target.
        with self._lock:
            if self.seen.is_set():
                return False
            self.seen.set()
            state['claimed'] = True
            return True

    def frontend(self, front, back, state):
        try:
            header = exact(front, 4)
            size = struct.unpack('!I', header)[0]
            if not 8 <= size <= 65536:
                raise ValueError('Invalid startup size')
            startup = exact(front, size - 4)
            if startup[:4] != struct.pack('!I', 196608):
                raise ValueError('Only test protocol 3.0 without encryption negotiation is supported')
            back.sendall(header + startup)
            while True:
                header, payload = frame(front)
                # psycopg uses the simple-query command for transaction completion.
                if header[:1] == b'Q' and payload.rstrip(b'\x00').strip().upper() == b'COMMIT':
                    if self._claim_commit(state) and self.mode == 'before_commit':
                        self._close(front, back)
                        self.finished.set()
                        return
                back.sendall(header + payload)
        except (EOFError, OSError):
            pass
        except Exception as error:
            self.errors.append(type(error).__name__)
        finally:
            self._close(front, back)

    def backend(self, front, back, state):
        try:
            while True:
                header, payload = frame(back)
                if state.get('claimed') and self.mode == 'after_commit':
                    if header[:1] == b'C' and payload == b'COMMIT\x00':
                        self.committed.set()
                        continue
                    if header[:1] == b'Z':
                        if payload != b'I' or not self.committed.is_set():
                            raise AssertionError('Expected a successfully committed idle transaction')
                        # Consume success from the real server, then close TCP before
                        # delivering either CommandComplete or ReadyForQuery to psycopg.
                        self.finished.set()
                        return
                front.sendall(header + payload)
        except (EOFError, OSError):
            pass
        except Exception as error:
            self.errors.append(type(error).__name__)
        finally:
            self._close(front, back)

    def handle(self, front):
        try:
            front.settimeout(15)
            back = socket.create_connection((self.target.hostname, self.target.port or 5432), timeout=15)
            back.settimeout(15)
            self._register(front, back)
            state = {}
            worker = Thread(target=self.frontend, args=(front, back, state), daemon=True)
            worker.start()
            self.backend(front, back, state)
            worker.join(timeout=5)
        except OSError:
            if not self.finished.is_set() and not self._closing:
                self.errors.append('SocketSetupError')
            self._close(front)

    def serve(self):
        while not self.finished.is_set() and not self._closing:
            try:
                front, _ = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            thread = Thread(target=self.handle, args=(front,), daemon=True)
            with self._lock:
                self._threads.append(thread)
            thread.start()

    def __enter__(self):
        self.listener = socket.socket()
        self.listener.bind(('127.0.0.1', 0))
        self.listener.listen(5)
        self.listener.settimeout(0.5)
        port = self.listener.getsockname()[1]
        userinfo = self.target.netloc.rsplit('@', 1)[0]
        self.url = urlunsplit(self.target._replace(netloc=userinfo + '@127.0.0.1:' + str(port)))
        self.thread = Thread(target=self.serve, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self._closing = True
        self.listener.close()
        with self._lock:
            streams = list(self._streams)
            threads = list(self._threads)
        self._close(*streams)
        self.finished.set()
        self.thread.join(timeout=20)
        for thread in threads:
            thread.join(timeout=20)
        assert not self.thread.is_alive(), 'Test TCP proxy did not stop'
        assert not any(thread.is_alive() for thread in threads), 'Test TCP proxy connection did not stop'


@pytest.mark.parametrize('url,mode', [
    ('postgresql://qa@remote.example/leafreef_test_ci?sslmode=disable', 'before_commit'),
    ('postgresql://qa@127.0.0.1/production?sslmode=disable', 'before_commit'),
    ('postgresql://qa@127.0.0.1/leafreef_test_ci?sslmode=require', 'before_commit'),
    ('postgresql://qa@127.0.0.1/leafreef_test_ci?sslmode=disable', 'unknown'),
])
def test_disconnect_proxy_rejects_unsafe_scope(url, mode):
    with pytest.raises(ValueError):
        CommitDisconnect(url, mode)


def test_disconnect_proxy_reads_fragmented_frames():
    left, right = socket.socketpair()
    try:
        packet = b'Q' + struct.pack('!I', 11) + b'COMMIT\x00'
        for part in (packet[:2], packet[2:5], packet[5:]):
            left.sendall(part)
        assert frame(right) == (packet[:5], b'COMMIT\x00')
    finally:
        left.close()
        right.close()


@pytest.mark.skipif(os.environ.get('LEAFREEF_PG_TEST_ENGINE') != 'native',
                    reason='Requires independent native PostgreSQL connections and loopback TCP fault injection')
@pytest.mark.parametrize('mode', ['before_commit', 'after_commit'])
def test_native_checkout_disconnect_retry_is_exactly_once(pg_client, monkeypatch, mode):
    zone = enable(pg_client)
    products.config(pg_client, stock=2)
    payload = {**products.purchase(zone, variant='default', mod='', price=550), 'request_key': 'd' * 32}
    original_db = m.db
    with CommitDisconnect(m.DATABASE_URL, mode) as proxy:
        # Checkout first sweeps due reservations for this phone on its own
        # connection; that selection is read-only (ROLLBACK), so the first
        # COMMIT the proxy can cut is the order-creation transaction itself.
        monkeypatch.setattr(m, 'db', partial(d.postgres_database, proxy.url, m.PG_SCHEMA))
        with pytest.raises(RuntimeError, match='PostgreSQL preview'):
            pg_client.post('/api/checkout', json=payload)
        assert proxy.finished.wait(5), 'TCP fault did not finish'
        assert proxy.seen.is_set(), 'The test did not reach COMMIT'
        assert proxy.committed.is_set() == (mode == 'after_commit')
        assert not proxy.errors, 'Test protocol proxy failed; details withheld'
    monkeypatch.setattr(m, 'db', original_db)
    expected = 1 if mode == 'after_commit' else 0
    with m.db() as conn:
        for table in ('orders', 'checkout_requests', 'stock_reservations', 'order_events'):
            assert conn.execute('SELECT count(*) FROM ' + table).fetchone()[0] == expected
        saved = conn.execute('SELECT id,token FROM orders').fetchone()
    assert products.options(pg_client)['stock'] == 2 - expected
    first = pg_client.post('/api/checkout', json=payload)
    second = pg_client.post('/api/checkout', json=payload)
    assert first.status_code == second.status_code == 200
    assert first.json()['id'] == second.json()['id']
    assert first.json()['token'] == second.json()['token']
    if saved:
        assert (first.json()['id'], first.json()['token']) == (saved['id'], saved['token'])
    assert products.options(pg_client)['stock'] == 1
    with m.db() as conn:
        for table in ('orders', 'checkout_requests', 'stock_reservations', 'order_events'):
            assert conn.execute('SELECT count(*) FROM ' + table).fetchone()[0] == 1
        assert conn.execute('SELECT sum(quantity) FROM stock_reservations').fetchone()[0] == 1
    assert pg_client.post('/api/checkout', json={**payload, 'notes': 'Different retry'}).status_code == 409
    assert products.options(pg_client)['stock'] == 1
