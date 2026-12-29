import stat

import pytest

from scripts import offsite_backup as o
from scripts.postgres_bundle import create as create_bundle


@pytest.fixture
def inputs(tmp_path):
    dump = tmp_path / 'source.dump'
    dump.write_bytes(b'PGDMPsynthetic-only' * 8)
    media = tmp_path / 'images'
    media.mkdir()
    (media / 'onion.webp').write_bytes(b'synthetic-image-bytes')
    settings = tmp_path / 'settings.env'
    settings.write_text('SYNTHETIC_SETTINGS=only\n')
    settings.chmod(0o600)
    bundle = tmp_path / 'backup.zip'
    create_bundle(dump, media, settings, bundle)
    key = tmp_path / 'offsite.key'
    key.write_bytes(b'synthetic-passphrase-only\n')
    key.chmod(0o600)
    return dump, media, settings, bundle, key


def test_encrypted_round_trip(inputs, tmp_path):
    dump, media, settings, bundle, key = inputs
    archive = tmp_path / 'backup.zip.gpg'
    result = o.create(bundle, key, archive)
    assert result['status'] == 'PASS' and result['bytes'] > 0 and len(result['sha256']) == 64
    assert stat.S_IMODE(archive.stat().st_mode) == 0o600
    ciphertext = archive.read_bytes()
    assert b'PGDMP' not in ciphertext and b'SYNTHETIC_SETTINGS' not in ciphertext
    target = tmp_path / 'recovered'
    o.extract(archive, key, target)
    for name, source in [('database.dump', dump), ('private.env', settings), ('media/onion.webp', media / 'onion.webp')]:
        assert (target / name).read_bytes() == source.read_bytes()
        assert stat.S_IMODE((target / name).stat().st_mode) == 0o600
    assert stat.S_IMODE(target.stat().st_mode) == 0o700
    verified = o.verify(archive, key)
    assert verified['status'] == 'PASS' and 'database.dump' in verified['files']


def test_existing_output_is_not_replaced(inputs, tmp_path):
    bundle, key = inputs[3], inputs[4]
    archive = tmp_path / 'backup.zip.gpg'
    o.create(bundle, key, archive)
    digest = archive.read_bytes()
    with pytest.raises(o.OffsiteError):
        o.create(bundle, key, archive)
    assert archive.read_bytes() == digest


def test_key_permissions_are_required(inputs, tmp_path):
    bundle, key = inputs[3], inputs[4]
    key.chmod(0o644)
    archive = tmp_path / 'backup.zip.gpg'
    with pytest.raises(o.OffsiteError):
        o.create(bundle, key, archive)
    assert not archive.exists()


def test_invalid_bundle_is_rejected_before_encryption(tmp_path):
    bad = tmp_path / 'bad.zip'
    bad.write_bytes(b'not-a-bundle')
    key = tmp_path / 'key'
    key.write_bytes(b'synthetic-passphrase\n')
    key.chmod(0o600)
    archive = tmp_path / 'out.gpg'
    with pytest.raises(o.OffsiteError):
        o.create(bad, key, archive)
    assert not archive.exists()


def test_tamper_wrong_key_and_existing_destination(inputs, tmp_path):
    bundle, key = inputs[3], inputs[4]
    archive = tmp_path / 'backup.zip.gpg'
    o.create(bundle, key, archive)
    target = tmp_path / 'recovered'
    o.extract(archive, key, target)
    with pytest.raises(o.OffsiteError):
        o.extract(archive, key, target)
    wrong = tmp_path / 'wrong.key'
    wrong.write_bytes(b'different-synthetic-passphrase\n')
    wrong.chmod(0o600)
    with pytest.raises(o.OffsiteError):
        o.extract(archive, wrong, tmp_path / 'recovered-wrong-key')
    assert not (tmp_path / 'recovered-wrong-key').exists()
    tampered = tmp_path / 'tampered.gpg'
    data = bytearray(archive.read_bytes())
    data[len(data) // 2] ^= 1
    tampered.write_bytes(bytes(data))
    with pytest.raises(o.OffsiteError):
        o.verify(tampered, key)
