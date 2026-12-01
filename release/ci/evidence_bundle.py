"""Produce source-bound CI evidence and aggregate verified main-push artifacts.

The record command runs in CI after tests and sanitization. The collect command
is owner-side, using authenticated GitHub CLI, explicit successful main-push
run IDs, API artifact digests and exact checkout identity. No artifact is run.
It does not qualify dependencies, a registry image or reproducibility.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from generate_release_manifest import JUNIT_TO_SUITE, parse_junit, build_manifest, dump_manifest
from source_fingerprint import compute_fingerprint
from validate_release_manifest import validate
from datetime import datetime, timezone
from validate_release_manifest import SUITE_CASE_GATES, SKIP_STRICT_SUITES
from ci.sanitize_junit import sanitize_tree
import xml.etree.ElementTree as ET

REPOSITORY = 'n923760-rgb/leafreef'
QUAL = '.github/workflows/qualification.yml'
NOTIFY = '.github/workflows/whatsapp-notifications.yml'
JOBS = {
    'regression': (QUAL, 'evidence-python-node', ('python-results.xml', 'node-results.xml')),
    'native-postgres': (QUAL, 'evidence-native-postgres', ('native-results.xml',)),
    'container-preview': (QUAL, 'evidence-release-identity', ('container-results.xml', 'backup-results.xml', 'identity-results.xml')),
    'browser-catalog': (QUAL, 'evidence-browser', ('browser-results.xml',)),
    'notification-postgres-and-mobile': (NOTIFY, 'evidence-notifications', ('notification-results.xml', 'ops-results.xml', 'notification-browser-results.xml')),
}
META = 'evidence-origin.json'
IMAGE_REPORT = 'image-check.json'
MAX_ARCHIVE = 32 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def execute(args, root=None):
    result = subprocess.run(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    require(result.returncode == 0, 'external command failed (details withheld)')
    return result.stdout


def source_identity(root):
    commit = execute(['git', 'rev-parse', 'HEAD'], root).decode().strip()
    tree = execute(['git', 'rev-parse', 'HEAD^{tree}'], root).decode().strip()
    execute(['git', 'diff', '--quiet', 'HEAD', '--'], root)
    entries = execute(['git', 'ls-tree', '-rz', 'HEAD'], root).split(b'\0')
    digest = hashlib.sha256()
    files = []
    for entry in filter(None, entries):
        meta, name = entry.split(b'\t', 1)
        mode, kind, oid = meta.split()
        require(mode in (b'100644', b'100755') and kind == b'blob', 'unsupported Git tree entry')
        # Hash Git blobs rather than generated build/evidence files.
        content = execute(['git', 'cat-file', 'blob', oid.decode()], root)
        files.append((name, sha(content)))
    for name, h in sorted(files):
        digest.update(name + b'\0' + h.encode() + b'\n')
    return {'commit': commit, 'tree': tree, 'fingerprint': digest.hexdigest(), 'fileCount': len(files)}


def read_results(folder, filenames, require_green=False):
    records = []
    for name in filenames:
        p = folder / name
        require(p.is_file() and not p.is_symlink(), 'mandatory JUnit file missing')
        require(p.stat().st_size <= MAX_ARCHIVE, 'JUnit too large')
        r = parse_junit(p, JUNIT_TO_SUITE[name])
        require(r['cases'] > r['skipped'], 'empty or entirely skipped JUnit result set')
        # Enforce the conservative upload format (no stdout/stderr, properties,
        # unknown attributes or free-form bodies). Re-sanitization must be stable.
        t = ET.parse(p)
        before = ET.tostring(t.getroot())
        sanitize_tree(t, folder.resolve())
        require(ET.tostring(t.getroot()) == before, 'JUnit is not in sanitized form')
        if require_green:
            gate = SUITE_CASE_GATES.get(r['suite'])
            require(gate is None or gate == r['cases'], 'unexpected mandatory case count')
            require(not r['failures'] and not r['errors'], 'failed mandatory evidence')
            require(r['suite'] not in SKIP_STRICT_SUITES or not r['skipped'], 'skipped mandatory evidence')
        records.append(r)
    return records


def record(root, folder, job):
    workflow, _, names = JOBS[job]
    identity = source_identity(root)
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'unexpected CI repository')
    require(os.environ.get('GITHUB_SHA') == identity['commit'], 'actual checkout differs from CI SHA')
    require(os.environ.get('GITHUB_JOB') == job, 'unexpected CI job')
    workflow_ref = os.environ.get('GITHUB_WORKFLOW_REF', '')
    require(workflow_ref.startswith(REPOSITORY + '/' + workflow + '@'), 'unexpected workflow')
    data = {'version': 1, 'repository': REPOSITORY, 'workflow': workflow, 'job': job,
            'runId': int(os.environ['GITHUB_RUN_ID']), 'runAttempt': int(os.environ['GITHUB_RUN_ATTEMPT']),
            'event': os.environ['GITHUB_EVENT_NAME'], 'source': identity,
            'results': read_results(folder, names)}
    if job == 'container-preview':
        data['imageReportSha256'] = sha((folder / IMAGE_REPORT).read_bytes())
        check_image_report(root, folder, identity, data['imageReportSha256'])
    (folder / META).write_text(json.dumps(data, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return data


def validate_origin(origin, job, expected_source, run):
    workflow, _, names = JOBS[job]
    expected = {'version': 1, 'repository': REPOSITORY, 'workflow': workflow, 'job': job,
                'runId': run['id'], 'runAttempt': run['run_attempt'], 'event': 'push',
                'source': expected_source}
    fields = set(expected) | {'results'}
    if job == 'container-preview':
        fields.add('imageReportSha256')
    require(set(origin) == fields, 'invalid origin fields')
    require(all(origin[k] == v for k, v in expected.items()), 'source/workflow/run identity mismatch')
    require([r['file'] for r in origin['results']] == list(names), 'missing/unexpected suite')


def verified_run(run, workflow, source, run_id):
    require(run['id'] == run_id and run['path'] == workflow, 'wrong workflow/run')
    require(run['head_repository']['full_name'] == REPOSITORY and run['repository']['full_name'] == REPOSITORY, 'wrong repository')
    require(run['head_sha'] == source['commit'] and run['head_branch'] == 'main' and run['event'] == 'push', 'not an exact main push')
    require(run['status'] == 'completed' and run['conclusion'] == 'success', 'CI run is not successful')
    require(type(run['run_attempt']) is int and run['run_attempt'] > 0, 'invalid run attempt')
    return run


def extract_artifact(raw, expected_digest, job, folder):
    require(len(raw) <= MAX_ARCHIVE, 'artifact archive exceeds limit')
    require(expected_digest == 'sha256:' + sha(raw), 'artifact archive digest mismatch or unavailable')
    names = set(JOBS[job][2]) | {META}
    if job == 'container-preview':
        names.add(IMAGE_REPORT)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos = z.infolist()
        require(len(infos) <= 200 and sum(i.file_size for i in infos) <= MAX_ARCHIVE, 'artifact expansion exceeds limit')
        found = set()
        for info in infos:
            path = PurePosixPath(info.filename)
            require(not path.is_absolute() and '..' not in path.parts and '\\' not in info.filename, 'unsafe archive path')
            require(not stat.S_ISLNK(info.external_attr >> 16), 'artifact symlink rejected')
            if info.is_dir():
                continue
            if path.name not in names:
                continue  # Never unpack or execute other artifact content.
            require(path.name not in found, 'duplicate evidence filename')
            found.add(path.name)
            (folder / path.name).write_bytes(z.read(info))
        require(found == names, 'artifact does not contain exact mandatory evidence')


def check_image_report(root, folder, identity, expected_hash):
    raw = (folder / IMAGE_REPORT).read_bytes()
    require(sha(raw) == expected_hash, 'image report digest mismatch')
    report = json.loads(raw)
    require(set(report) == {'imageId', 'platform', 'commit', 'tree', 'dockerfile',
                            'dockerfileSha256', 'packagedFileCount', 'nonRoot', 'packages'}, 'unexpected image report fields')
    require(re.fullmatch(r'sha256:[0-9a-f]{64}', report['imageId']), 'invalid local image ID')
    require(report['platform'] == 'linux/amd64' and report['nonRoot'] is True, 'wrong platform or runtime user')
    require(report['commit'] == identity['commit'] and report['tree'] == identity['tree'], 'image source mismatch')
    require(report['dockerfile'] == 'Dockerfile.postgres-preview', 'wrong production Dockerfile')
    require(report['dockerfileSha256'] == sha((root / report['dockerfile']).read_bytes()), 'Dockerfile mismatch')
    require(report['packagedFileCount'] == sum(1 for p in (root / 'app').rglob('*') if p.is_file() and '__pycache__' not in p.parts), 'image file count mismatch')
    require(isinstance(report['packages'], list) and all(set(p) == {'name', 'version'} and
            re.fullmatch(r'[A-Za-z0-9_.-]+', p['name']) and re.fullmatch(r'[A-Za-z0-9_.+!-]+', p['version']) for p in report['packages']), 'invalid dependency inventory')
    require(any(p['name'].lower() == 'psycopg' for p in report['packages']), 'PostgreSQL dependency missing')
    from runtime_lock import check_packages
    check_packages(root, report['packages'])
    return report


def api(path):
    return json.loads(execute(['gh', 'api', path]))


def collect(root, out, qualification_id, notification_id):
    source = source_identity(root)
    out = out.resolve()
    require(out.parent.is_dir() and not out.exists(), 'output directory must not exist')
    require(not out.is_relative_to(root.resolve()), 'evidence output must be outside the source checkout')
    runs = {}
    artifacts = {}
    for workflow, rid in ((QUAL, qualification_id), (NOTIFY, notification_id)):
        prefix = f'repos/{REPOSITORY}/actions/runs/{rid}'
        runs[workflow] = verified_run(api(prefix), workflow, source, rid)
        payload = api(prefix + '/artifacts?per_page=100')
        require(payload['total_count'] <= 100, 'artifact listing is incomplete')
        artifacts[workflow] = payload['artifacts']
    out.mkdir(mode=0o700)
    junit = out / 'junit'
    junit.mkdir(mode=0o700)
    origins = []
    image_report = None
    for job, (workflow, artifact_name, names) in JOBS.items():
        run = runs[workflow]
        matches = [a for a in artifacts[workflow] if a['name'] == artifact_name and not a['expired']]
        require(len(matches) == 1, 'mandatory artifact missing or ambiguous')
        a = matches[0]
        require(type(a['size_in_bytes']) is int and 0 < a['size_in_bytes'] <= MAX_ARCHIVE, 'artifact size outside limits')
        raw = execute(['gh', 'api', f'repos/{REPOSITORY}/actions/artifacts/{a["id"]}/zip'])
        jobdir = out / job
        jobdir.mkdir(mode=0o700)
        extract_artifact(raw, a.get('digest'), job, jobdir)
        origin = json.loads((jobdir / META).read_text(encoding='utf-8'))
        validate_origin(origin, job, source, run)
        actual = read_results(jobdir, names, require_green=True)
        require(actual == origin['results'], 'artifact JUnit hash/count mismatch')
        if job == 'container-preview':
            image_report = check_image_report(root, jobdir, source, origin['imageReportSha256'])
        for name in names:
            (junit / name).write_bytes((jobdir / name).read_bytes())
        origins.append({'artifactId': a['id'], 'artifactDigest': a['digest'], 'origin': origin})
    # Recheck run attempt and result to avoid accepting a concurrently rerun job.
    for workflow, run in runs.items():
        latest = verified_run(api(f'repos/{REPOSITORY}/actions/runs/{run["id"]}'), workflow, source, run['id'])
        require(latest['run_attempt'] == run['run_attempt'], 'run attempt changed during collection')
    require(image_report is not None, 'image report missing')
    # The owner must use a clean checkout. Compare filesystem-based manifest
    # identity against the actual tracked Git source used by both CI workflows.
    record = compute_fingerprint(root)
    require(record['fingerprint'] == source['fingerprint'] and record['fileCount'] == source['fileCount'],
            'owner checkout contains additional or modified source files')
    manifest = build_manifest(root, version='7.1.0', tag=None, channel='candidate',
        commit=source['commit'], tree=source['tree'], commit_source='ci', platform='linux/amd64',
        image_tag='leafreef-postgres-preview:ci', local_image_id=image_report['imageId'],
        registry_digest=None, base_image_digest=None, run_id=str(qualification_id),
        generated_at=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), junit_dirs=(junit,))
    manifest_path = out / 'release-manifest.json'
    manifest_path.write_text(dump_manifest(manifest), encoding='utf-8')
    require(manifest['evidence']['completeness'] == 'complete' and validate(manifest_path, root, 'ci', junit).ok,
            'aggregated manifest failed CI verification')
    report = {'status': 'CI_EVIDENCE_COLLECTED_NOT_RELEASE_QUALIFIED', 'source': source, 'artifacts': origins,
              'imageReportSha256': sha((out / 'container-preview' / IMAGE_REPORT).read_bytes()),
              'manifestSha256': sha(manifest_path.read_bytes()), 'releaseQualified': False}
    (out / 'aggregation.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sp = p.add_subparsers(dest='mode', required=True)
    r = sp.add_parser('record'); r.add_argument('--root', type=Path, default=Path('.')); r.add_argument('--folder', type=Path, required=True); r.add_argument('--job', choices=JOBS, required=True)
    c = sp.add_parser('collect'); c.add_argument('--root', type=Path, default=Path('.')); c.add_argument('--out', type=Path, required=True); c.add_argument('--qualification-run', type=int, required=True); c.add_argument('--notification-run', type=int, required=True)
    a = p.parse_args()
    try:
        report = record(a.root, a.folder, a.job) if a.mode == 'record' else collect(a.root, a.out, a.qualification_run, a.notification_run)
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, zipfile.BadZipFile) as e:
        print('BLOCKED: evidence verification failed: ' + type(e).__name__, file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
