import json
from pathlib import Path
import sqlite3
import stat
from zipfile import ZipFile, ZIP_DEFLATED

import pytest
from scripts.data_archive import backup, restore, verify


@pytest.fixture()
def saved_data(tmp_path):
    data = tmp_path / 'source'
    data.mkdir()
    media = data / 'media'
    media.mkdir()
    (media / 'current.webp').write_bytes(b'photo-fixture')
    (media / 'unused.webp').write_bytes(b'unreferenced')
    (data / '.env').write_text('ADMIN_PASSWORD=DO_NOT_ARCHIVE')
    db = data / 'leafreef.db'
    with sqlite3.connect(db) as conn:
        conn.executescript('''
        CREATE TABLE categories(id TEXT PRIMARY KEY, name TEXT);
        CREATE TABLE products(id TEXT PRIMARY KEY, image TEXT, stock INTEGER);
        CREATE TABLE config(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE orders(id TEXT PRIMARY KEY, token TEXT, total INTEGER, payment_status TEXT);
        INSERT INTO categories VALUES ('c','اختبار');
        INSERT INTO products VALUES ('p','/media/current.webp',3);
        INSERT INTO config VALUES ('shop_active','1');
        INSERT INTO config VALUES ('minimum_halalas','5000');
        INSERT INTO orders VALUES ('o','private-test-token',1750,'awaiting_transfer');
        ''')
    return db, media, tmp_path / 'backup.zip'


def test_round_trip_keeps_order_inventory_and_photos_but_closes_intake(saved_data, tmp_path):
    db, media, archive = saved_data
    assert backup(db, media, archive) == 1
    assert verify(archive) == 1
    assert stat.S_IMODE(archive.stat().st_mode) == 0o600
    with ZipFile(archive) as z:
        assert set(z.namelist()) == {'manifest.json', 'leafreef.db', 'media/current.webp'}
    destination = tmp_path / 'restored'
    assert restore(archive, destination) == 1
    assert not (destination / 'RESTORE_INCOMPLETE').exists()
    assert not list(destination.glob('*.db-wal'))
    assert not list(destination.glob('*.db-shm'))
    assert (destination / 'media/current.webp').read_bytes() == b'photo-fixture'
    with sqlite3.connect(destination / 'leafreef.db') as conn:
        assert conn.execute('SELECT * FROM orders').fetchone() == ('o', 'private-test-token', 1750, 'awaiting_transfer')
        assert conn.execute('SELECT stock FROM products').fetchone()[0] == 3
        assert dict(conn.execute('SELECT * FROM config')) == {'shop_active':'0', 'minimum_halalas':'5000'}
    with sqlite3.connect(db) as conn:
        assert dict(conn.execute('SELECT * FROM config'))['shop_active'] == '1'


def test_snapshot_includes_committed_wal_without_copying_wal_files(saved_data, tmp_path):
    db, media, archive = saved_data
    with sqlite3.connect(db) as conn:
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute("UPDATE products SET stock=2")
        conn.commit()
        backup(db, media, archive)
    restore(archive, tmp_path / 'restored')
    with sqlite3.connect(tmp_path / 'restored/leafreef.db') as conn:
        assert conn.execute('SELECT stock FROM products').fetchone()[0] == 2


def test_existing_archive_and_restore_destination_never_overwritten(saved_data, tmp_path):
    db, media, archive = saved_data
    backup(db, media, archive)
    original = archive.read_bytes()
    with pytest.raises(FileExistsError):
        backup(db, media, archive)
    assert archive.read_bytes() == original
    existing = tmp_path / 'existing'
    existing.mkdir()
    (existing / 'keep').write_text('retain')
    with pytest.raises(ValueError, match='already exists'):
        restore(archive, existing)
    assert (existing / 'keep').read_text() == 'retain'


def rewrite_archive(source, output, change):
    with ZipFile(source) as z:
        files = {n:z.read(n) for n in z.namelist()}
    change(files)
    with ZipFile(output, 'w', ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)


def test_checksum_corruption_is_rejected_before_creating_destination(saved_data, tmp_path):
    db, media, archive = saved_data
    backup(db, media, archive)
    bad = tmp_path / 'bad.zip'
    rewrite_archive(archive, bad, lambda files: files.update({'media/current.webp': b'wrong-fixture'}))
    with pytest.raises(ValueError, match='checksum'):
        restore(bad, tmp_path / 'restored')
    assert not (tmp_path / 'restored').exists()


@pytest.mark.parametrize('name', ['../escaped', '/absolute', 'media/../escaped', '.env'])
def test_unexpected_archive_paths_are_rejected(saved_data, tmp_path, name):
    db, media, archive = saved_data
    backup(db, media, archive)
    bad = tmp_path / 'bad.zip'
    rewrite_archive(archive, bad, lambda files: files.update({name: b'unsafe'}))
    with pytest.raises(ValueError, match='unsafe'):
        restore(bad, tmp_path / 'restored')
    assert not (tmp_path / 'restored').exists()
    assert not (tmp_path / 'escaped').exists()


def test_missing_or_symlinked_referenced_photo_refuses_backup(saved_data, tmp_path):
    db, media, archive = saved_data
    (media / 'current.webp').unlink()
    with pytest.raises(ValueError, match='photo'):
        backup(db, media, archive)
    assert not archive.exists()
    outside = tmp_path / 'private'
    outside.write_bytes(b'not-product-photo')
    (media / 'current.webp').symlink_to(outside)
    with pytest.raises(ValueError, match='unsafe'):
        backup(db, media, archive)
    assert not archive.exists()

from test_checkout import AUTH, client, enable, order
from app import main as m


def test_real_store_round_trip_preserves_image_order_and_disables_new_orders(client, tmp_path, monkeypatch):
    from io import BytesIO
    from PIL import Image
    media = tmp_path / 'media'
    monkeypatch.setattr(m, 'MEDIA_PATH', media)
    zone = enable(client)
    png = BytesIO()
    Image.new('RGB', (16, 16), 'green').save(png, 'PNG')
    upload = client.post('/api/admin/products/BAS-ONI-150/image', auth=AUTH,
                         files={'image': ('test.png', png.getvalue(), 'image/png')})
    assert upload.status_code == 200
    image = upload.json()['image']
    placed = client.post('/api/checkout', json=order(zone))
    assert placed.status_code == 200
    oid = placed.json()['id']
    before = client.get('/api/admin/data', auth=AUTH).json()
    archive = tmp_path / 'real-store.zip'
    backup(m.DB_PATH, media, archive)
    restored = tmp_path / 'restored-store'
    restore(archive, restored)
    monkeypatch.setattr(m, 'DB_PATH', restored / 'leafreef.db')
    monkeypatch.setattr(m, 'MEDIA_PATH', restored / 'media')
    after = client.get('/api/admin/data', auth=AUTH).json()
    assert before['products'] == after['products']
    assert before['orders'] == after['orders']
    assert any(o['id'] == oid for o in after['orders'])
    assert client.get(image).status_code == 200
    assert client.get('/api/catalog').json()['shop_active'] is False
    assert client.post('/api/checkout', json=order(zone)).status_code == 409


def test_incomplete_restore_blocks_app_startup_and_backup(saved_data, tmp_path, monkeypatch):
    db, media, archive = saved_data
    (db.parent / 'RESTORE_INCOMPLETE').write_text('incomplete')
    monkeypatch.setattr(m, 'DB_PATH', db)
    with pytest.raises(RuntimeError, match='incomplete'):
        m.start_db()
    with pytest.raises(ValueError, match='incomplete'):
        backup(db, media, archive)
    assert not archive.exists()


def test_cli_verification_and_invalid_archive_return_clear_exit_codes(saved_data, tmp_path):
    import subprocess
    import sys
    db, media, archive = saved_data
    backup(db, media, archive)
    script = Path(__file__).parents[1] / 'scripts/data_archive.py'
    success = subprocess.run([sys.executable, str(script), 'verify', str(archive)], capture_output=True, text=True)
    assert success.returncode == 0
    assert 'OK: verify' in success.stdout
    invalid = tmp_path / 'invalid.zip'
    invalid.write_bytes(b'not-a-zip')
    failed = subprocess.run([sys.executable, str(script), 'restore', str(invalid), '--destination', str(tmp_path/'new')], capture_output=True, text=True)
    assert failed.returncode == 1
    assert 'BadZipFile' in failed.stderr
    assert 'Traceback' not in failed.stderr
    assert 'private-test-token' not in success.stdout + failed.stderr
    assert not (tmp_path / 'new').exists()
