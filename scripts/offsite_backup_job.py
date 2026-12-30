#!/usr/bin/env python3
"""Scheduled offsite-backup job: bundle -> encrypt -> verify -> retain.

Local automation only. This job never chooses an upload destination and
contains no credentials: uploading and alerting are optional owner-supplied
commands (LEAFREEF_BACKUP_UPLOAD_CMD / LEAFREEF_BACKUP_ALERT_CMD) that stay
unset until the owner approves a destination and an alert channel. The job
refuses to run unless LEAFREEF_BACKUP_ENABLED=1, so installing the systemd
timer template alone changes nothing. See docs/OFFSITE_BACKUP.md.

Run from the repository root:  python -m scripts.offsite_backup_job [--dry-run]
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

from scripts import offsite_backup
from scripts.postgres_bundle import create as create_bundle

ARCHIVE_RE = re.compile(r'^leafreef-offsite-(\d{8}T\d{6}Z)\.zip\.gpg$')
STATUS_NAME = 'last-backup-status.json'


class JobError(Exception):
    """Operator-facing failure without customer data or secret values."""


def config_from_env(env):
    cfg = {
        'enabled': env.get('LEAFREEF_BACKUP_ENABLED', '0') == '1',
        'dump': env.get('LEAFREEF_BACKUP_DUMP', ''),
        'media': env.get('LEAFREEF_BACKUP_MEDIA_DIR', ''),
        'settings': env.get('LEAFREEF_BACKUP_SETTINGS', ''),
        'key_file': env.get('LEAFREEF_BACKUP_KEY_FILE', ''),
        'output_dir': env.get('LEAFREEF_BACKUP_OUTPUT_DIR', ''),
        'keep_daily': env.get('LEAFREEF_BACKUP_KEEP_DAILY', '7'),
        'keep_weekly': env.get('LEAFREEF_BACKUP_KEEP_WEEKLY', '4'),
        'upload_cmd': env.get('LEAFREEF_BACKUP_UPLOAD_CMD', '').strip(),
        'alert_cmd': env.get('LEAFREEF_BACKUP_ALERT_CMD', '').strip(),
    }
    for name in ('keep_daily', 'keep_weekly'):
        try:
            cfg[name] = int(cfg[name])
        except ValueError:
            raise JobError(name + ' must be an integer') from None
        if not 0 <= cfg[name] <= 366:
            raise JobError(name + ' out of range')
    return cfg


def validate(cfg):
    if not cfg['enabled']:
        raise JobError('LEAFREEF_BACKUP_ENABLED is not 1; refusing to run '
                       '(owner must approve destination, key custody and schedule first)')
    env_names = {'dump': 'LEAFREEF_BACKUP_DUMP', 'media': 'LEAFREEF_BACKUP_MEDIA_DIR',
                 'settings': 'LEAFREEF_BACKUP_SETTINGS',
                 'key_file': 'LEAFREEF_BACKUP_KEY_FILE',
                 'output_dir': 'LEAFREEF_BACKUP_OUTPUT_DIR'}
    for name, env_name in env_names.items():
        if not cfg[name]:
            raise JobError(env_name + ' is not set')
    if not Path(cfg['dump']).is_file():
        raise JobError('backup dump file does not exist')
    if not Path(cfg['media']).is_dir():
        raise JobError('backup media directory does not exist')
    if not Path(cfg['settings']).is_file():
        raise JobError('backup settings file does not exist')
    if not Path(cfg['key_file']).is_file():
        raise JobError('backup key file does not exist')


def select_prune(names, keep_daily, keep_weekly):
    """Return archive names to delete under daily+weekly retention.

    Keeps the newest ``keep_daily`` archives, then the newest archive of
    each of the next ``keep_weekly`` distinct ISO weeks. Only names matching
    this job's own pattern are ever considered; anything else is untouched.
    """
    dated = []
    for name in names:
        match = ARCHIVE_RE.match(name)
        if match:
            stamp = datetime.strptime(match.group(1), '%Y%m%dT%H%M%SZ')
            dated.append((stamp, name))
    dated.sort(reverse=True)
    keep = {name for _stamp, name in dated[:keep_daily]}
    weeks = set()
    for stamp, name in dated[keep_daily:]:
        week = stamp.isocalendar()[:2]
        if week not in weeks and len(weeks) < keep_weekly:
            weeks.add(week)
            keep.add(name)
    return sorted(name for _stamp, name in dated if name not in keep)


def _run_hook(command, extra_env, argument=None):
    """Run an owner-supplied hook without a shell; never pass secret values."""
    argv = shlex.split(command)
    if not argv:
        return
    if argument is not None:
        argv.append(str(argument))
    env = {k: v for k, v in os.environ.items()
           if not any(word in k.upper() for word in ('KEY', 'SECRET', 'TOKEN', 'PASSWORD'))}
    env.update(extra_env)
    result = subprocess.run(argv, env=env, capture_output=True, timeout=1800)
    if result.returncode != 0:
        raise JobError('owner hook command failed with exit code ' + str(result.returncode))


def _write_status(output_dir, payload):
    status = Path(output_dir) / STATUS_NAME
    tmp = status.with_suffix('.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        json.dump(payload, handle, ensure_ascii=False, sort_keys=True)
        handle.write('\n')
    os.replace(tmp, status)


def run(env=None, now=None, dry_run=False):
    cfg = config_from_env(os.environ if env is None else env)
    validate(cfg)
    output_dir = Path(cfg['output_dir'])
    if dry_run:
        return {'status': 'DRY_RUN', 'output_dir': str(output_dir),
                'keep_daily': cfg['keep_daily'], 'keep_weekly': cfg['keep_weekly'],
                'upload_configured': bool(cfg['upload_cmd']),
                'alert_configured': bool(cfg['alert_cmd'])}
    now = now or datetime.now(timezone.utc)
    stamp = now.strftime('%Y%m%dT%H%M%SZ')
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    bundle = output_dir / ('leafreef-offsite-' + stamp + '.zip')
    archive = output_dir / ('leafreef-offsite-' + stamp + '.zip.gpg')
    try:
        create_bundle(Path(cfg['dump']), Path(cfg['media']),
                      Path(cfg['settings']), bundle)
        result = offsite_backup.create(bundle, Path(cfg['key_file']), archive)
        offsite_backup.verify(archive, Path(cfg['key_file']))
    except Exception as error:
        archive.unlink(missing_ok=True)
        raise JobError('backup creation/verification failed: '
                       + type(error).__name__) from None
    finally:
        # The plaintext bundle contains private.env; it must not outlive
        # encryption, on success or failure.
        bundle.unlink(missing_ok=True)
    uploaded = False
    if cfg['upload_cmd']:
        _run_hook(cfg['upload_cmd'],
                  {'LEAFREEF_BACKUP_ARCHIVE': archive.name,
                   'LEAFREEF_BACKUP_SHA256': result['sha256']}, archive)
        uploaded = True
    pruned = select_prune([p.name for p in output_dir.iterdir()],
                          cfg['keep_daily'], cfg['keep_weekly'])
    for name in pruned:
        (output_dir / name).unlink(missing_ok=True)
    payload = {'status': 'PASS', 'finished_at': now.isoformat(),
               'archive': archive.name, 'bytes': result['bytes'],
               'sha256': result['sha256'], 'uploaded': uploaded,
               'pruned': len(pruned)}
    _write_status(output_dir, payload)
    return payload


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true',
                        help='validate configuration and print the plan only')
    args = parser.parse_args(argv)
    try:
        result = run(dry_run=args.dry_run)
    except Exception as error:
        print('FAIL: ' + str(error), file=sys.stderr)
        # Best-effort failure alert + status, only when already configured.
        try:
            cfg = config_from_env(os.environ)
            if cfg['output_dir'] and Path(cfg['output_dir']).is_dir():
                _write_status(cfg['output_dir'],
                              {'status': 'FAIL',
                               'finished_at': datetime.now(timezone.utc).isoformat(),
                               'error': type(error).__name__})
            if cfg['alert_cmd']:
                _run_hook(cfg['alert_cmd'],
                          {'LEAFREEF_BACKUP_STATUS': 'FAIL',
                           'LEAFREEF_BACKUP_ERROR': type(error).__name__})
        except Exception:
            pass
        return 1
    print('PASS: ' + json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
