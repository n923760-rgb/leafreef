"""Check the actual isolated PostgreSQL application image before qualification."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path


def run(*args):
    p = subprocess.run(args, capture_output=True, timeout=120)
    if p.returncode:
        raise RuntimeError('image identity probe failed')
    return p.stdout


def check(root, tag, expected_commit, expected_tree, expected_version):
    meta = json.loads(run('docker', 'image', 'inspect', tag))[0]
    labels = meta['Config']['Labels']
    if (meta['Os'], meta['Architecture']) != ('linux', 'amd64'):
        raise ValueError('wrong platform')
    if (labels['org.opencontainers.image.revision'], labels['site.leafreef.source-tree'],
            labels['org.opencontainers.image.version']) != (expected_commit, expected_tree, expected_version):
        raise ValueError('image source label mismatch')
    base_ref = next(line.split("=", 1)[1] for line in (root / "Dockerfile.postgres-preview").read_text().splitlines() if line.startswith("ARG PYTHON_BASE_IMAGE="))
    if labels.get("site.leafreef.base-image") != base_ref:
        raise ValueError("image base reference mismatch")
    script = r'''
import hashlib,json,os
from pathlib import Path
from importlib.metadata import distributions
root=Path('/srv/app/app')
files={}
for p in root.rglob('*'):
    if p.is_symlink(): raise SystemExit('symlink')
    if p.is_file(): files[p.relative_to(root).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
print(json.dumps({'uid':os.getuid(),'files':files,'packages':sorted([{'name':d.metadata['Name'],'version':d.version} for d in distributions()],key=lambda d:d['name'].lower())}))
'''
    probe = json.loads(run('docker', 'run', '--rm', '--pull', 'never', '--network', 'none', '--read-only',
                           '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--entrypoint', 'python',
                           meta['Id'], '-I', '-B', '-c', script))
    source = root / 'app'
    files = {}
    for path in source.rglob('*'):
        if path.is_symlink():
            raise ValueError('source symlink')
        if path.is_file():
            files[path.relative_to(source).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    if probe['uid'] == 0 or probe['files'] != files:
        raise ValueError('image application files or runtime user mismatch')
    if not any(p['name'].lower() == 'psycopg' for p in probe['packages']):
        raise ValueError('PostgreSQL runtime dependency missing')
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from runtime_lock import check_packages
    check_packages(root, probe['packages'])
    return {'imageId': meta['Id'], 'platform': 'linux/amd64', 'commit': expected_commit, 'tree': expected_tree,
            'dockerfile': 'Dockerfile.postgres-preview', 'dockerfileSha256': hashlib.sha256((root / 'Dockerfile.postgres-preview').read_bytes()).hexdigest(),
            'packagedFileCount': len(files), 'nonRoot': True, 'packages': probe['packages']}


def main():
    p = argparse.ArgumentParser(); p.add_argument('--root', type=Path, default=Path('.')); p.add_argument('--tag', required=True)
    p.add_argument('--commit', required=True); p.add_argument('--tree', required=True); p.add_argument('--version', required=True); p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    report = check(a.root, a.tag, a.commit, a.tree, a.version)
    a.out.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print('PASS: isolated image identity and application content')

if __name__ == '__main__':
    main()
