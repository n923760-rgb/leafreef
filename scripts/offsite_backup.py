#!/usr/bin/env python3
"""Encrypted off-host backup archive for Leaf reef; never uploads or schedules."""
import argparse
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import tempfile

from scripts.postgres_bundle import stage


class OffsiteError(Exception):
    """Operator-facing failure without customer data or secret values."""


def regular(path, label):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise OffsiteError(label + ' must be a regular file')
    return path


def private_key(path):
    path = regular(path, 'Key file')
    if stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise OffsiteError('Key file must have owner-only permissions (0600)')
    return path


def validate_bundle(bundle):
    """Validate the verified bundle format before encrypting it."""
    bundle = regular(bundle, 'Bundle')
    with tempfile.TemporaryDirectory(prefix='.leafreef-offsite-check-') as temporary:
        try:
            stage(bundle, Path(temporary) / 'staged')
        except Exception:
            raise OffsiteError('Bundle failed integrity validation') from None
    return bundle


def gpg_encrypt(bundle, key, staged):
    try:
        result = subprocess.run([
            'gpg', '--batch', '--yes', '--quiet', '--pinentry-mode', 'loopback',
            '--passphrase-file', str(key), '--symmetric', '--cipher-algo', 'AES256',
            '--s2k-mode', '3', '--s2k-digest-algo', 'SHA512', '--s2k-count', '65011712',
            '--compress-algo', 'none', '--output', str(staged), str(bundle),
        ], capture_output=True)
    except OSError:
        raise OffsiteError('GnuPG is required for encrypted archives') from None
    if result.returncode != 0 or not staged.is_file() or staged.stat().st_size < 64:
        raise OffsiteError('Archive encryption failed')


def gpg_decrypt(archive, key, staged):
    try:
        result = subprocess.run([
            'gpg', '--batch', '--yes', '--quiet', '--pinentry-mode', 'loopback',
            '--passphrase-file', str(key), '--decrypt', '--output', str(staged), str(archive),
        ], capture_output=True)
    except OSError:
        raise OffsiteError('GnuPG is required for encrypted archives') from None
    if result.returncode != 0 or not staged.is_file():
        raise OffsiteError('Archive decryption failed')


def digest(path):
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def create(bundle, key, output):
    bundle = validate_bundle(bundle)
    key = private_key(key)
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise OffsiteError('Output archive already exists; refusing to replace it')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.leafreef-offsite-', dir=output.parent) as temporary:
        work = Path(temporary)
        work.chmod(0o700)
        staged = work / 'archive.gpg'
        gpg_encrypt(bundle, key, staged)
        staged.chmod(0o600)
        os.link(staged, output)
    return {'status': 'PASS', 'bytes': output.stat().st_size, 'sha256': digest(output)}


def extract(archive, key, destination):
    """Decrypt and stage a private recovery directory without running SQL."""
    archive = regular(archive, 'Archive')
    key = private_key(key)
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise OffsiteError('Recovery destination must be new')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.leafreef-offsite-restore-', dir=destination.parent) as temporary:
        work = Path(temporary)
        work.chmod(0o700)
        staged_zip = work / 'bundle.zip'
        gpg_decrypt(archive, key, staged_zip)
        try:
            stage(staged_zip, destination)
        except Exception:
            raise OffsiteError('Decrypted bundle failed integrity validation') from None
    return destination


def verify(archive, key):
    with tempfile.TemporaryDirectory(prefix='.leafreef-offsite-verify-') as temporary:
        destination = Path(temporary) / 'recovered'
        extract(archive, key, destination)
        files = sorted(str(path.relative_to(destination)) for path in destination.rglob('*') if path.is_file())
        if not {'database.dump', 'private.env'} <= set(files):
            raise OffsiteError('Recovered archive is incomplete')
        return {'status': 'PASS', 'files': files}


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    create_cmd = sub.add_parser('create')
    create_cmd.add_argument('--bundle', required=True, type=Path)
    create_cmd.add_argument('--key-file', required=True, type=Path)
    create_cmd.add_argument('--output', required=True, type=Path)
    verify_cmd = sub.add_parser('verify')
    verify_cmd.add_argument('--archive', required=True, type=Path)
    verify_cmd.add_argument('--key-file', required=True, type=Path)
    restore_cmd = sub.add_parser('restore')
    restore_cmd.add_argument('--archive', required=True, type=Path)
    restore_cmd.add_argument('--key-file', required=True, type=Path)
    restore_cmd.add_argument('--destination', required=True, type=Path)
    args = vars(parser.parse_args())
    action = args.pop('action')
    try:
        if action == 'create':
            result = create(**args)
            print('PASS: encrypted archive created sha256=' + result['sha256'])
        elif action == 'verify':
            result = verify(**args)
            print('PASS: archive decrypted and validated files=' + str(len(result['files'])))
        else:
            extract(**args)
            print('PASS: archive restored to a new private directory; database restoration is a separate step')
    except Exception:
        parser.exit(1, 'Offsite archive operation failed; private diagnostics withheld\n')


if __name__ == '__main__':
    main()
