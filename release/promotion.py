#!/usr/bin/env python3
"""Transport the exact CI-tested image; never deploy or restore a database."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from ci import evidence_bundle as eb
from ci import check_image

ARCHIVE = 'qualified-image.tar.gz'
META = 'image-transport.json'
LIMIT = 1024 * 1024 * 1024
TAR_LIMIT = 2 * LIMIT


def file_digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def promotion_tag(commit, run_id, attempt):
    eb.require(re.fullmatch(r'[0-9a-f]{40}', commit), 'invalid commit')
    eb.require(type(run_id) is int and run_id > 0 and type(attempt) is int and attempt > 0,
               'invalid run identity')
    return f'leafreef-qualified:{commit}-{run_id}-{attempt}'


def archive_identity(path, tag, image_id):
    """Inspect Docker save metadata without extracting or executing any layer."""
    eb.require(re.fullmatch(r'sha256:[0-9a-f]{64}', image_id), 'invalid image ID')
    eb.require(0 < path.stat().st_size <= LIMIT, 'archive size outside bounds')
    digest = image_id.split(':', 1)[1]
    configs = {digest + '.json', 'blobs/sha256/' + digest}
    found = {}
    seen = set()
    total = 0
    with tarfile.open(path, 'r|*') as archive:
        for member in archive:
            name = member.name
            pure = PurePosixPath(name)
            eb.require(not pure.is_absolute() and '..' not in pure.parts and '\\' not in name,
                       'unsafe image archive path')
            name = pure.as_posix()
            eb.require(name not in seen, 'duplicate image archive path')
            seen.add(name)
            total += member.size
            eb.require(len(seen) <= 20000 and total <= TAR_LIMIT, 'image archive expansion limit')
            if name == 'manifest.json' or name in configs:
                eb.require(member.isfile() and 0 < member.size <= 4 * 1024 * 1024,
                           'invalid image metadata entry')
                stream = archive.extractfile(member)
                eb.require(stream is not None, 'image metadata unreadable')
                found[name] = stream.read()
    entries = json.loads(found.get('manifest.json', b'[]'))
    eb.require(isinstance(entries, list) and len(entries) == 1, 'expected exactly one saved image')
    entry = entries[0]
    eb.require(entry.get('RepoTags') == [tag], 'unexpected saved image tags')
    config = entry.get('Config')
    eb.require(config in configs and config in found, 'expected image config missing')
    eb.require(hashlib.sha256(found[config]).hexdigest() == digest, 'saved image config mismatch')
    layers = entry.get('Layers')
    eb.require(isinstance(layers, list) and layers and all(isinstance(p, str) and p in seen for p in layers),
               'saved image layers missing')
    return json.loads(found[config])


def new_output(root, out):
    out = out.resolve()
    eb.require(out.parent.is_dir() and not out.exists(), 'output directory must not exist')
    eb.require(not out.is_relative_to(root.resolve()), 'output must be outside source')
    out.mkdir(mode=0o700)
    return out


def export_image(root, image_report, out):
    source = eb.source_identity(root)
    eb.require(os.environ.get('GITHUB_REPOSITORY') == eb.REPOSITORY and
               os.environ.get('GITHUB_SHA') == source['commit'] and
               os.environ.get('GITHUB_JOB') == 'container-preview', 'unexpected CI identity')
    run_id, attempt = int(os.environ['GITHUB_RUN_ID']), int(os.environ['GITHUB_RUN_ATTEMPT'])
    event = os.environ['GITHUB_EVENT_NAME']
    eb.require(event in ('push', 'pull_request', 'workflow_dispatch'), 'unexpected CI event')
    image_report = image_report.resolve()
    report_hash = file_digest(image_report)
    eb.require(image_report.name == eb.IMAGE_REPORT, 'unexpected image report name')
    report = eb.check_image_report(root, image_report.parent, source, report_hash)
    image_id = report['imageId']
    actual = check_image.check(root, 'leafreef-postgres-preview:ci', source['commit'],
                               source['tree'], os.environ['RELEASE_VERSION'])
    eb.require(actual == report, 'tested image identity changed')
    tag = promotion_tag(source['commit'], run_id, attempt)
    out = new_output(root, out)
    eb.execute(['docker', 'tag', image_id, tag])
    raw = out / 'image.tar'
    try:
        subprocess.run(['docker', 'save', '-o', str(raw), tag], check=True, timeout=600)
        eb.require(0 < raw.stat().st_size <= TAR_LIMIT, 'uncompressed image too large')
        with raw.open('rb') as src, (out / ARCHIVE).open('wb') as dst:
            with gzip.GzipFile(filename='', mode='wb', fileobj=dst, mtime=0, compresslevel=3) as gz:
                shutil.copyfileobj(src, gz, 1024 * 1024)
        archive_identity(out / ARCHIVE, tag, image_id)
        # Exercise Docker's real import path on the runner, not just a TAR parser.
        eb.execute(['docker', 'image', 'rm', tag])
        subprocess.run(['docker', 'load', '-i', str(out / ARCHIVE)], check=True, timeout=600)
        restored = check_image.check(root, tag, source['commit'], source['tree'],
                                     os.environ['RELEASE_VERSION'])
        eb.require(restored == report, 'round-trip image differs from tested image')
    finally:
        raw.unlink(missing_ok=True)
    metadata = {'version': 1, 'repository': eb.REPOSITORY, 'source': source, 'runId': run_id,
                'runAttempt': attempt, 'event': event, 'imageId': image_id, 'tag': tag,
                'imageReportSha256': report_hash, 'archiveSha256': file_digest(out / ARCHIVE),
                'archiveBytes': (out / ARCHIVE).stat().st_size}
    (out / META).write_text(json.dumps(metadata, indent=2, sort_keys=True) + '\n')
    print('TESTED_IMAGE_EXPORTED=PASS')


def unpack_transport(path, expected_digest, out):
    eb.require(0 < path.stat().st_size <= LIMIT, 'artifact ZIP size outside bounds')
    eb.require(expected_digest == 'sha256:' + file_digest(path), 'artifact ZIP digest mismatch')
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        eb.require(len(infos) == 2 and {i.filename for i in infos} == {ARCHIVE, META},
                   'unexpected transport archive entries')
        for info in infos:
            eb.require(not info.is_dir() and not stat.S_ISLNK(info.external_attr >> 16),
                       'invalid ZIP entry')
            cap = 65536 if info.filename == META else LIMIT
            eb.require(0 < info.file_size <= cap, 'transport entry size outside bounds')
            with archive.open(info) as src, (out / info.filename).open('xb') as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)


def check_transport(out, source, run, image_report_hash, image_id):
    metadata = json.loads((out / META).read_text())
    tag = promotion_tag(source['commit'], run['id'], run['run_attempt'])
    expected = {'version': 1, 'repository': eb.REPOSITORY, 'source': source,
                'runId': run['id'], 'runAttempt': run['run_attempt'], 'event': 'push',
                'imageId': image_id, 'tag': tag, 'imageReportSha256': image_report_hash,
                'archiveSha256': file_digest(out / ARCHIVE),
                'archiveBytes': (out / ARCHIVE).stat().st_size}
    eb.require(metadata == expected, 'transport metadata differs from verified evidence')
    archive_identity(out / ARCHIVE, tag, image_id)
    return metadata


def verify_main(root, source, qualification_id, notification_id):
    prefix = f'repos/{eb.REPOSITORY}'
    main = eb.api(prefix + '/branches/main')
    eb.require(main['protected'] is True and main['commit']['sha'] == source['commit'],
               'main is not the exact protected source')
    return [eb.verified_run(eb.api(prefix + f'/actions/runs/{rid}'), workflow, source, rid)
            for workflow, rid in ((eb.QUAL, qualification_id), (eb.NOTIFY, notification_id))]


def verify_loaded_image(root, out, metadata, image_report):
    """Verify CI config identity separately from the daemon-local runtime ID.

    The containerd image store can identify a single-platform image by its OCI
    manifest digest. Only accept that alternate ID after proving the same
    config bytes and ordered diff IDs through a fresh local Docker save.
    """
    tag, expected_id = metadata['tag'], metadata['imageId']
    before = json.loads(eb.execute(['docker', 'image', 'inspect', tag]))
    eb.require(len(before) == 1, 'ambiguous loaded image')
    before = before[0]
    local_id = before['Id']
    eb.require(re.fullmatch(r'sha256:[0-9a-f]{64}', local_id), 'invalid local runtime image ID')
    if local_id != expected_id:
        descriptor = before.get('Descriptor') or {}
        eb.require(descriptor.get('digest') == local_id and
                   descriptor.get('mediaType') == 'application/vnd.oci.image.manifest.v1+json',
                   'alternate image ID is not a single OCI manifest')
        expected_config = archive_identity(out / ARCHIVE, tag, expected_id)
        with tempfile.TemporaryDirectory(prefix='local-image-', dir=out) as tmp:
            saved = Path(tmp) / 'image.tar'
            subprocess.run(['docker', 'image', 'save', '-o', str(saved), tag],
                           check=True, timeout=600)
            local_config = archive_identity(saved, tag, expected_id)
        expected_layers = expected_config.get('rootfs', {}).get('diff_ids')
        eb.require(isinstance(expected_layers, list) and bool(expected_layers) and
                   all(isinstance(layer, str) and re.fullmatch(r'sha256:[0-9a-f]{64}', layer)
                       for layer in expected_layers) and
                   expected_config == local_config and
                   before.get('RootFS', {}).get('Layers') == expected_layers,
                   'loaded image config or ordered root filesystem differs')
    actual = check_image.check(root, tag, metadata['source']['commit'],
                               metadata['source']['tree'], '7.1.0')
    eb.require(actual == dict(image_report, imageId=local_id),
               'loaded image differs from tested image')
    after = json.loads(eb.execute(['docker', 'image', 'inspect', tag]))
    eb.require(len(after) == 1 and after[0]['Id'] == local_id and
               after[0].get('RootFS') == before.get('RootFS') and
               after[0].get('Descriptor') == before.get('Descriptor'),
               'candidate image changed during verification')
    return local_id


def download_and_verify(root, out, qualification_id, notification_id, load=False):
    source = eb.source_identity(root)
    runs = verify_main(root, source, qualification_id, notification_id)
    run = runs[0]
    out = new_output(root, out)
    aggregation = eb.collect(root, out / 'evidence', qualification_id, notification_id)
    eb.require(aggregation['source'] == source, 'aggregation source mismatch')
    image_report = json.loads((out / 'evidence' / 'container-preview' / eb.IMAGE_REPORT).read_text())
    prefix = f'repos/{eb.REPOSITORY}/actions'
    payload = eb.api(prefix + f'/runs/{qualification_id}/artifacts?per_page=100')
    eb.require(payload['total_count'] <= 100, 'incomplete artifact listing')
    name = f"qualified-postgres-image-{run['run_attempt']}"
    matches = [a for a in payload['artifacts'] if a['name'] == name and not a['expired']]
    eb.require(len(matches) == 1, 'qualified image artifact missing or ambiguous')
    artifact = matches[0]
    eb.require(0 < artifact['size_in_bytes'] <= LIMIT, 'artifact size outside bounds')
    archive_zip = out / 'transport.zip'
    with archive_zip.open('xb') as stream:
        subprocess.run(['gh', 'api', prefix + f"/artifacts/{artifact['id']}/zip"],
                       stdout=stream, check=True, timeout=600)
    unpack_transport(archive_zip, artifact.get('digest'), out)
    metadata = check_transport(out, source, run, aggregation['imageReportSha256'], image_report['imageId'])
    latest = verify_main(root, source, qualification_id, notification_id)
    eb.require([r['run_attempt'] for r in latest] == [r['run_attempt'] for r in runs],
               'CI attempt changed')
    archive_zip.unlink()
    local_id = None
    if load:
        # Do not accidentally import into a remotely selected Docker daemon.
        eb.require(not os.environ.get('DOCKER_CONTEXT') and
                   os.environ.get('DOCKER_HOST', 'unix:///var/run/docker.sock') == 'unix:///var/run/docker.sock',
                   'local Docker socket required for promotion')
        os.environ['DOCKER_HOST'] = 'unix:///var/run/docker.sock'
        # Import only a unique candidate tag; no Compose, container or volume commands.
        existing = eb.execute(['docker', 'image', 'ls', '--no-trunc', '--filter',
                               'reference=' + metadata['tag'], '--format', '{{.ID}}']).decode().splitlines()
        if existing:
            eb.require(len(set(existing)) == 1, 'candidate tag collision')
            eb.require(verify_loaded_image(root, out, metadata, image_report) == existing[0],
                       'candidate tag collision')
        subprocess.run(['docker', 'load', '-i', str(out / ARCHIVE)], check=True, timeout=600)
        local_id = verify_loaded_image(root, out, metadata, image_report)
    report = {'status': 'QUALIFIED_IMAGE_VERIFIED', 'source': source, 'imageId': metadata['imageId'],
              'tag': metadata['tag'], 'artifactId': artifact['id'], 'artifactDigest': artifact['digest'],
              'archiveSha256': metadata['archiveSha256'], 'manifestSha256': aggregation['manifestSha256'],
              'localImageId': local_id, 'loaded': load, 'deployed': False, 'releaseQualified': False}
    (out / 'promotion-review.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps(report, indent=2))


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='action', required=True)
    export = sub.add_parser('export')
    export.add_argument('--root', type=Path, default=Path('.'))
    export.add_argument('--out', type=Path, required=True)
    export.add_argument('--image-report', type=Path, required=True)
    verify = sub.add_parser('verify')
    verify.add_argument('--root', type=Path, default=Path('.'))
    verify.add_argument('--out', type=Path, required=True)
    verify.add_argument('--qualification-run', type=int, required=True)
    verify.add_argument('--notification-run', type=int, required=True)
    verify.add_argument('--load', action='store_true', help='Import the verified image without starting a container')
    a = p.parse_args()
    if a.action == 'export':
        export_image(a.root, a.image_report, a.out)
    else:
        download_and_verify(a.root, a.out, a.qualification_run, a.notification_run, a.load)


if __name__ == '__main__':
    main()
