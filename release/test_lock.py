"""Validate owner-supplied hashed Python closure and the candidate npm lock.

This checks evidence consistency, not historical provenance or full release readiness.
"""
import argparse
import base64
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

DIRECT = {'@electric-sql/pglite': '0.5.14', '@electric-sql/pglite-socket': '0.2.17'}
PIN = re.compile(r'([a-z0-9-]+)==([A-Za-z0-9_.+!-]+) --hash=sha256:([0-9a-f]{64})')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pins(raw):
    result = {}
    for line in raw.decode('utf-8').splitlines():
        m = PIN.fullmatch(line)
        require(m is not None and m[1] not in result, 'invalid or duplicate hashed requirement')
        result[m[1]] = (m[2], m[3])
    require(bool(result), 'empty lock')
    return result


def check_python(root, name, document=None):
    require(name in ('dev', 'test'), 'unexpected Python lock group')
    folder = root / 'release/locks'
    doc = document if document is not None else json.loads((folder / (name+'-lock.json')).read_text())
    contract = doc['pythonClosure']
    p = folder / (name+'-linux-amd64.txt')
    e = folder / (name+'-wheel-evidence.json')
    require(contract['path'] == p.relative_to(root).as_posix() and contract['evidencePath'] == e.relative_to(root).as_posix(), 'unexpected Python evidence path')
    raw, evidence = p.read_bytes(), e.read_bytes()
    require(sha(raw) == contract['sha256'] and sha(evidence) == contract['evidenceSha256'], 'Python evidence digest mismatch')
    ev = json.loads(evidence)
    rows = pins(raw)
    status_pair = (ev['status'], contract['status'])
    require(status_pair == ('PASS', 'OWNER_REPORTED_HASHED_INSTALL_PASS') or
            (status_pair == ('REGISTRY_METADATA_CANDIDATE', 'REGISTRY_METADATA_CANDIDATE')
             and doc['complete'] is False), 'Python evidence status mismatch')
    require(ev['platform'] == contract['platform'] == 'linux/amd64' and
            ev['python'] == contract['python'] == '3.12.16', 'Python evidence platform mismatch')
    require(ev['lockSha256'] == sha(raw) and ev['count'] == contract['packageCount'] == len(rows) == len(ev['packages']), 'Python evidence count/hash mismatch')
    require(rows == {x['name']: (x['version'], x['sha256']) for x in ev['packages']}, 'wheel evidence inventory mismatch')
    declared = doc['dependencies']
    require(len(declared) == len(rows) and all(len(x['hashes']) == 1 and x['declared'] == '==' + x['resolved'] for x in declared), 'lock metadata incomplete')
    require(rows == {x['name']: (x['resolved'], x['hashes'][0].removeprefix('sha256:')) for x in declared}, 'lock metadata differs from wheel inventory')
    runtime = pins((folder / 'runtime-postgres-linux-amd64.txt').read_bytes())
    require(all(runtime[k] == v for k,v in rows.items() if k in runtime), 'runtime/test dependency mismatch')
    if name == 'test':
        require(all(rows.get(k) == v for k,v in runtime.items()), 'test lock omits runtime dependency')
        require({'pytest','pglast','playwright','jsonschema'} <= rows.keys(), 'missing required test tool')
    else:
        require({'pgserver','pglast','psycopg','psycopg-binary'} <= rows.keys(), 'missing required development tool')
    return rows


def check_npm(folder):
    package = json.loads((folder / 'package.json').read_text())
    lock = json.loads((folder / 'package-lock.json').read_text())
    require(package['dependencies'] == DIRECT and package['private'] is True and not package.get('scripts'), 'unexpected npm inputs')
    require(lock['lockfileVersion'] == 3 and lock['name'] == package['name'] and lock['version'] == package['version'], 'unexpected npm lock format')
    packages = lock['packages']
    require(packages['']['dependencies'] == DIRECT, 'npm root dependencies mismatch')
    for name, version in DIRECT.items():
        require(packages['node_modules/'+name]['version'] == version, 'direct npm version mismatch')
    for name, row in packages.items():
        if not name:
            continue
        require(name.startswith('node_modules/') and '..' not in name.split('/') and not row.get('link'), 'unexpected npm package path')
        url = urlsplit(row.get('resolved',''))
        require(url.scheme == 'https' and url.netloc == 'registry.npmjs.org' and not url.query and not url.fragment and url.path.endswith('.tgz'), 'unexpected npm registry source')
        require(isinstance(row.get('version'),str) and re.fullmatch(r'\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.\-]+)?',row['version']), 'unexpected npm version')
        match = re.fullmatch(r'sha512-([A-Za-z0-9+/]+={0,2})',row.get('integrity',''))
        require(match is not None and len(base64.b64decode(match[1],validate=True)) == 64, 'missing npm SHA-512 integrity')
    return len(packages)-1


def main():
    p=argparse.ArgumentParser(); p.add_argument('--root', type=Path, default=Path('.')); p.add_argument('--require-npm', action='store_true'); a=p.parse_args()
    for group in ('dev','test'):
        print(group.upper()+'_PYTHON_LOCK='+str(len(check_python(a.root,group)))+'/PASS')
    if a.require_npm:
        print('NPM_LOCK='+str(check_npm(a.root/'release/locks/npm'))+'/PASS')


if __name__ == '__main__':
    main()
