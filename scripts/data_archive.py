#!/usr/bin/env python3
"""Portable SQLite development backups. No secrets, deployment or payment actions."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import stat
import tempfile
from datetime import datetime, timezone
from zipfile import ZipFile, ZIP_DEFLATED, BadZipFile

class ArchiveError(ValueError):
    """Safe, operator-facing validation failure without customer data."""


MAX_TOTAL = 8 * 1024**3
MAX_MANIFEST = 2 * 1024**2


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def connect_readonly(path):
    return sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)


def check_database(path):
    with closing(connect_readonly(path)) as conn:
        if conn.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise ArchiveError('Database integrity check failed')
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'products', 'categories', 'orders', 'config'}.issubset(tables):
            raise ArchiveError('Not a Leaf reef database')
        refs = set()
        # Hidden banners still own their images and must survive a restore.
        row = conn.execute("SELECT value FROM config WHERE key='storefront_banners_v1'").fetchone()
        banner_images = []
        if row:
            try:
                items = json.loads(row[0])
                if not isinstance(items, list) or len(items) > 30:
                    raise ValueError()
                for item in items:
                    image = item['image']
                    if image and not re.fullmatch(r'/media/[a-f0-9]{32}\.webp', image):
                        raise ValueError()
                    banner_images.append((image,))
            except (ValueError, KeyError, TypeError):
                raise ArchiveError('Invalid banner image reference') from None
        for (image,) in [*conn.execute('SELECT image FROM products WHERE image IS NOT NULL'), *banner_images]:
            if not isinstance(image, str):
                raise ArchiveError('Invalid product image reference')
            if image.startswith('/media/'):
                name = image.removeprefix('/media/')
                if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', name):
                    raise ArchiveError('Unsafe media reference in database')
                refs.add('media/' + name)
        return refs


def valid_name(name):
    return name == 'leafreef.db' or bool(re.fullmatch(r'media/[A-Za-z0-9][A-Za-z0-9._-]{0,127}', name))


def backup(database, media, output):
    database, media, output = Path(database), Path(media), Path(output)
    if (database.parent / 'RESTORE_INCOMPLETE').exists():
        raise ArchiveError('Source data restore is incomplete')
    if not database.is_file() or database.is_symlink():
        raise ArchiveError('Database must be an existing regular file')
    output.parent.mkdir(parents=True, exist_ok=True)
    # Build privately beside the destination, then publish without overwriting it.
    with tempfile.TemporaryDirectory(prefix='.leafreef-backup-', dir=output.parent) as tmp:
        work = Path(tmp)
        snapshot = work / 'leafreef.db'
        source = connect_readonly(database)
        target = sqlite3.connect(snapshot)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        refs = check_database(snapshot)
        files = {'leafreef.db': snapshot}
        for name in sorted(refs):
            photo = media / PurePosixPath(name).name
            if media.is_symlink() or not photo.is_file() or photo.is_symlink():
                raise ArchiveError('A referenced product photo is missing or unsafe; backup not created')
            copied = work / name
            copied.parent.mkdir(exist_ok=True)
            shutil.copyfile(photo, copied)
            files[name] = copied
        if sum(p.stat().st_size for p in files.values()) > MAX_TOTAL:
            raise ArchiveError('Backup exceeds the supported size limit')
        manifest = {'format': 'leafreef-sqlite', 'version': 1,
                    'created_utc': datetime.now(timezone.utc).isoformat(),
                    'files': {name: {'bytes': p.stat().st_size, 'sha256': digest(p)} for name, p in files.items()}}
        content = json.dumps(manifest, ensure_ascii=False).encode()
        if len(content) > MAX_MANIFEST:
            raise ArchiveError('Backup manifest exceeds the supported size limit')
        archive = work / 'archive.zip'
        with ZipFile(archive, 'w', ZIP_DEFLATED) as z:
            z.writestr('manifest.json', content)
            for name, path in files.items():
                z.write(path, name)
        archive.chmod(0o600)
        verify(archive)
        # Atomic no-clobber publication on the same filesystem.
        os.link(archive, output)
    return len(refs)


def unpack_verified(archive, work):
    with ZipFile(archive) as z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        if len(names) != len(set(names)) or 'manifest.json' not in names:
            raise ArchiveError('Duplicate archive members or missing manifest')
        if z.getinfo('manifest.json').file_size > MAX_MANIFEST:
            raise ArchiveError('Manifest too large')
        manifest = json.loads(z.read('manifest.json'))
        if manifest.get('format') != 'leafreef-sqlite' or manifest.get('version') != 1:
            raise ArchiveError('Unsupported backup format')
        files = manifest.get('files')
        if not isinstance(files, dict) or 'leafreef.db' not in files:
            raise ArchiveError('Missing database metadata')
        if set(names) != {'manifest.json', *files} or not all(valid_name(n) for n in files):
            raise ArchiveError('Unexpected or unsafe archive paths')
        if sum(i.file_size for i in infos) > MAX_TOTAL:
            raise ArchiveError('Archive exceeds the supported size limit')
        for name, meta in files.items():
            info = z.getinfo(name)
            if stat.S_ISLNK(info.external_attr >> 16) or not isinstance(meta, dict):
                raise ArchiveError('Unsafe archive member')
            if type(meta.get('bytes')) is not int or info.file_size != meta['bytes']:
                raise ArchiveError('File size mismatch')
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with z.open(name) as source, path.open('xb') as dest:
                shutil.copyfileobj(source, dest)
            path.chmod(0o600)
            if digest(path) != meta.get('sha256'):
                raise ArchiveError('Backup checksum mismatch')
        refs = check_database(work / 'leafreef.db')
        if refs != set(files) - {'leafreef.db'}:
            raise ArchiveError('Product photos do not match the database snapshot')
        return len(refs)


def verify(archive):
    with tempfile.TemporaryDirectory(prefix='leafreef-verify-') as tmp:
        return unpack_verified(Path(archive), Path(tmp))


def restore(archive, destination):
    destination = Path(destination).absolute()
    # Never restore over an existing directory, even an empty one or a symlink.
    if os.path.lexists(destination):
        raise ArchiveError('Restore destination already exists; choose a new directory')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.leafreef-restore-', dir=destination.parent) as tmp:
        work = Path(tmp) / 'data'
        work.mkdir(mode=0o700)
        photos = unpack_verified(Path(archive), work)
        # Restored copies always start with order intake closed. Payment/order
        # records and inventory are preserved; .env is never included.
        with closing(sqlite3.connect(work / 'leafreef.db')) as conn:
            conn.execute("UPDATE config SET value='0' WHERE key='shop_active'")
            conn.commit()
        (work / 'media').mkdir(mode=0o700, exist_ok=True)
        # Reserve a new destination exclusively. Partial copies remain marked
        # on failure and are never silently retried or overwritten.
        destination.mkdir(mode=0o700)
        marker = destination / 'RESTORE_INCOMPLETE'
        marker.write_text('Do not start the application until restore completes.\n')
        marker.chmod(0o600)
        for path in work.iterdir():
            shutil.move(str(path), destination / path.name)
        marker.unlink()
    return photos


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    b = commands.add_parser('backup')
    b.add_argument('--database', required=True)
    b.add_argument('--media', required=True)
    b.add_argument('--output', required=True)
    v = commands.add_parser('verify')
    v.add_argument('archive')
    r = commands.add_parser('restore')
    r.add_argument('archive')
    r.add_argument('--destination', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'backup':
            count = backup(args.database, args.media, args.output)
        elif args.command == 'verify':
            count = verify(args.archive)
        else:
            count = restore(args.archive, args.destination)
    except ArchiveError as exc:
        parser.exit(1, 'FAILED: ' + str(exc) + '; no existing data was replaced.\n')
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError, RuntimeError, BadZipFile) as exc:
        # No database rows, account references, customer data or secrets logged.
        parser.exit(1, 'FAILED: ' + type(exc).__name__ + '; no existing data was replaced.\n')
    print(f'OK: {args.command}; {count} referenced product photos checked.')


if __name__ == '__main__':
    main()
