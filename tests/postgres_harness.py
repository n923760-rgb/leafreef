"""Local, synthetic PostgreSQL wire harness shared by integration tests only."""
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time

import pytest


@contextmanager
def embedded_database(sql):
    if not all(os.environ.get(k) for k in ('LEAFREEF_PGLITE_MODULE','LEAFREEF_PGLITE_SOCKET_MODULE')):
        pytest.skip('Set optional embedded PostgreSQL and socket module paths')
    pytest.importorskip('psycopg')
    with tempfile.TemporaryDirectory(prefix='leafreef-wire-') as temp:
        ready=Path(temp)/'ready'
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
        process=subprocess.Popen(['node',str(Path(__file__).with_name('postgres_preview_server.mjs')),str(sql),str(port),str(ready)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        failed=False
        try:
            deadline=time.monotonic()+30
            while not ready.exists() and process.poll() is None and time.monotonic()<deadline:time.sleep(.05)
            assert ready.exists(),'Embedded PostgreSQL wire server did not become ready'
            yield f'postgresql://postgres@127.0.0.1:{port}/postgres?sslmode=disable'
        except BaseException:
            failed=True
            raise
        finally:
            process.terminate()
            try:_,diagnostic=process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill();_,diagnostic=process.communicate(timeout=5)
            if failed and diagnostic:
                # Synthetic fixtures only; keep protocol diagnostics private.
                fd=os.open(str(sql)+'.wire.log',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,'wb') as log:log.write(diagnostic)
