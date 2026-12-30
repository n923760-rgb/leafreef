"""Scheduled offsite-backup job: gates, retention, hooks (PR5).

Synthetic data only; no upload destination or alert channel is contacted —
hooks are local marker scripts standing in for owner-approved commands.
"""
from datetime import datetime, timezone
import json
import stat

import pytest

from scripts import offsite_backup_job as job


@pytest.fixture()
def env(tmp_path):
    dump = tmp_path / 'source.dump'
    dump.write_bytes(b'PGDMPsynthetic-only' * 8)
    media = tmp_path / 'images'
    media.mkdir()
    (media / 'onion.webp').write_bytes(b'synthetic-image-bytes')
    settings = tmp_path / 'settings.env'
    settings.write_text('SYNTHETIC_SETTINGS=only\n')
    settings.chmod(0o600)
    key = tmp_path / 'offsite.key'
    key.write_bytes(b'synthetic-passphrase-only\n')
    key.chmod(0o600)
    return {
        'LEAFREEF_BACKUP_ENABLED': '1',
        'LEAFREEF_BACKUP_DUMP': str(dump),
        'LEAFREEF_BACKUP_MEDIA_DIR': str(media),
        'LEAFREEF_BACKUP_SETTINGS': str(settings),
        'LEAFREEF_BACKUP_KEY_FILE': str(key),
        'LEAFREEF_BACKUP_OUTPUT_DIR': str(tmp_path / 'out'),
    }


def test_disabled_by_default_refuses_to_run(env):
    env['LEAFREEF_BACKUP_ENABLED'] = '0'
    with pytest.raises(job.JobError, match='refusing to run'):
        job.run(env=env)
    del env['LEAFREEF_BACKUP_ENABLED']
    with pytest.raises(job.JobError, match='refusing to run'):
        job.run(env=env)


def test_missing_configuration_is_named(env):
    env['LEAFREEF_BACKUP_KEY_FILE'] = ''
    with pytest.raises(job.JobError, match='LEAFREEF_BACKUP_KEY_FILE'):
        job.run(env=env)


def test_dry_run_validates_without_writing(env, tmp_path):
    result = job.run(env=env, dry_run=True)
    assert result['status'] == 'DRY_RUN'
    assert result['keep_daily'] == 7 and result['keep_weekly'] == 4
    assert result['upload_configured'] is False
    assert not (tmp_path / 'out').exists()


def test_run_encrypts_verifies_and_deletes_plaintext_bundle(env, tmp_path):
    now = datetime(2026, 12, 30, 0, 30, tzinfo=timezone.utc)
    result = job.run(env=env, now=now)
    assert result['status'] == 'PASS' and result['uploaded'] is False
    out = tmp_path / 'out'
    archive = out / 'leafreef-offsite-20261230T003000Z.zip.gpg'
    assert archive.is_file()
    assert stat.S_IMODE(archive.stat().st_mode) == 0o600
    # Plaintext bundle (contains private settings) must not survive.
    assert not list(out.glob('*.zip'))
    assert b'SYNTHETIC_SETTINGS' not in archive.read_bytes()
    status = json.loads((out / job.STATUS_NAME).read_text())
    assert status['status'] == 'PASS' and status['archive'] == archive.name
    assert 'synthetic-passphrase' not in json.dumps(status)


def test_retention_keeps_seven_daily_plus_four_weekly():
    # 20 consecutive days ending 2026-12-30.
    names = [f'leafreef-offsite-202612{day:02d}T003000Z.zip.gpg'
             for day in range(11, 31)]
    names.append('unrelated-file.txt')
    pruned = job.select_prune(names, keep_daily=7, keep_weekly=4)
    kept = [n for n in names if n not in pruned]
    assert 'unrelated-file.txt' in kept
    archives_kept = [n for n in kept if n.endswith('.gpg')]
    # Newest 7 daily (24..30) plus newest of each earlier ISO week present.
    assert len(archives_kept) <= 7 + 4
    assert 'leafreef-offsite-20261230T003000Z.zip.gpg' in archives_kept
    assert all(n.startswith('leafreef-offsite-') for n in pruned)


def test_retention_zero_keeps_nothing_matching():
    names = ['leafreef-offsite-20261230T003000Z.zip.gpg', 'keep-me.txt']
    assert job.select_prune(names, 0, 0) == ['leafreef-offsite-20261230T003000Z.zip.gpg']


def test_upload_hook_receives_archive_path_without_secrets(env, tmp_path, monkeypatch):
    marker = tmp_path / 'uploaded.txt'
    hook = tmp_path / 'upload-hook.py'
    hook.write_text(
        'import os, sys\n'
        f'open({str(marker)!r}, "w").write(sys.argv[-1] + "|" + '
        'os.environ.get("LEAFREEF_BACKUP_SHA256", "") + "|" + '
        'str("LEAFREEF_BACKUP_KEY_FILE" in os.environ))\n')
    monkeypatch.setenv('LEAFREEF_BACKUP_KEY_FILE', env['LEAFREEF_BACKUP_KEY_FILE'])
    env['LEAFREEF_BACKUP_UPLOAD_CMD'] = f'python3 {hook}'
    result = job.run(env=env, now=datetime(2026, 12, 30, tzinfo=timezone.utc))
    assert result['uploaded'] is True
    recorded = marker.read_text()
    assert recorded.split('|')[0].endswith('.zip.gpg')
    assert len(recorded.split('|')[1]) == 64
    assert recorded.endswith('|False')  # key path stripped from hook env


def test_main_failure_writes_status_and_alerts(env, tmp_path, monkeypatch):
    out = tmp_path / 'out'
    out.mkdir()
    marker = tmp_path / 'alerted.txt'
    hook = tmp_path / 'alert-hook.py'
    hook.write_text(
        'import os\n'
        f'open({str(marker)!r}, "w").write(os.environ.get("LEAFREEF_BACKUP_STATUS", ""))\n')
    broken = dict(env)
    broken['LEAFREEF_BACKUP_DUMP'] = str(tmp_path / 'missing.dump')
    broken['LEAFREEF_BACKUP_ALERT_CMD'] = f'python3 {hook}'
    for name, value in broken.items():
        monkeypatch.setenv(name, value)
    assert job.main([]) == 1
    assert marker.read_text() == 'FAIL'
    status = json.loads((out / job.STATUS_NAME).read_text())
    assert status['status'] == 'FAIL'
