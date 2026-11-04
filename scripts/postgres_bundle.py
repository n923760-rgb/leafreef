"""Private offline PostgreSQL recovery bundle; stages files, never runs SQL."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

LIMIT = 1024**3


def allowed(name):
    return name in ('database.dump', 'private.env') or bool(re.fullmatch(r'media/[A-Za-z0-9][A-Za-z0-9._-]{0,127}', name))


def regular(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Expected regular input file')
    return path


def create(dump, media, settings, output):
    """Caller must pause writes and supply a verified pg_dump custom archive."""
    dump, settings = regular(dump), regular(settings)
    media, output = Path(media), Path(output)
    if media.is_symlink() or not media.is_dir():
        raise ValueError('Expected media directory')
    with dump.open('rb') as source:
        if source.read(5) != b'PGDMP':
            raise ValueError('Expected PostgreSQL custom archive')
    if settings.stat().st_mode & 0o077:
        raise ValueError('Private settings must have owner-only permissions')
    inputs = {'database.dump': dump, 'private.env': settings}
    for path in media.iterdir():
        name = 'media/' + path.name
        if not allowed(name):
            raise ValueError('Unsafe media filename')
        inputs[name] = regular(path)
    if sum(p.stat().st_size for p in inputs.values()) > LIMIT:
        raise ValueError('Bundle exceeds size limit')
    # Exclusive publication: never replace an existing backup or follow a symlink.
    with tempfile.TemporaryDirectory(prefix='.leafreef-bundle-', dir=output.parent) as temporary:
        staged = Path(temporary) / 'bundle.zip'
        fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as target, ZipFile(target, 'w', ZIP_DEFLATED) as archive:
            manifest = {}
            for name, path in inputs.items():
                data = path.read_bytes()
                manifest[name] = {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
                archive.writestr(name, data)
            archive.writestr('manifest.json', json.dumps({'version': 1, 'files': manifest}))
        os.link(staged, output)  # Publish only the complete file, without replacing a destination.


def stage(bundle, destination):
    """Validate all entries before publishing a new private staging directory."""
    bundle, destination = regular(bundle), Path(destination)
    if destination.exists() or destination.is_symlink():
        raise ValueError('Recovery destination must be new')
    with ZipFile(bundle) as archive:
        entries = archive.infolist()
        names = [i.filename for i in entries]
        if len(set(names)) != len(names) or set(names) - {'manifest.json'} != {n for n in names if allowed(n)}:
            raise ValueError('Unsafe or duplicate archive entries')
        if names.count('manifest.json') != 1 or sum(i.file_size for i in entries) > LIMIT:
            raise ValueError('Invalid bundle size or manifest')
        if archive.getinfo('manifest.json').file_size > 2 * 1024**2:
            raise ValueError('Manifest exceeds size limit')
        manifest = json.loads(archive.read('manifest.json'))
        files = manifest.get('files', {})
        if manifest.get('version') != 1 or set(files) != set(names) - {'manifest.json'} or not {'database.dump', 'private.env'} <= set(files):
            raise ValueError('Invalid bundle manifest')
        with tempfile.TemporaryDirectory(prefix='.leafreef-recovery-', dir=destination.parent) as temporary:
            work = Path(temporary) / 'stage'
            work.mkdir(mode=0o700)
            (work / 'media').mkdir(mode=0o700)
            for name, expected in files.items():
                data = archive.read(name)
                if len(data) != expected['size'] or hashlib.sha256(data).hexdigest() != expected['sha256']:
                    raise ValueError('Bundle integrity check failed')
                if name == 'database.dump' and not data.startswith(b'PGDMP'):
                    raise ValueError('Invalid database archive header')
                fd = os.open(work / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, 'wb') as target:
                    target.write(data)
            # mkdir is exclusive; copy only into the directory this call created.
            destination.mkdir(mode=0o700)
            try:
                shutil.copytree(work, destination, dirs_exist_ok=True)
            except BaseException:
                shutil.rmtree(destination)
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    backup = sub.add_parser('create')
    for name in ('dump', 'media', 'settings', 'output'):
        backup.add_argument('--' + name, required=True, type=Path)
    restore = sub.add_parser('stage')
    restore.add_argument('--bundle', required=True, type=Path)
    restore.add_argument('--destination', required=True, type=Path)
    args = vars(parser.parse_args())
    action = args.pop('action')
    try:
        (create if action == 'create' else stage)(**args)
    except Exception:
        parser.exit(1, 'Bundle operation failed; private diagnostics withheld\n')
    print('PASS: private bundle operation completed; database restoration is a separate step')


if __name__ == '__main__':
    main()
