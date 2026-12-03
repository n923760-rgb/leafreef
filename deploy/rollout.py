#!/usr/bin/env python3
"""Image-only Compose rollout. Production is not invoked by CI."""
from __future__ import annotations

import argparse
import copy
import fcntl
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'release'))

from ci import evidence_bundle as eb
from ci import check_image
from source_fingerprint import compute_fingerprint
from promotion import download_and_verify
from scripts import prepare_release_backup as backup

APP = 'leafreef'
DB = 'postgres'
PRODUCTION = 'leafreef-postgres-preview'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def command_output(command, env, timeout=120):
    result = subprocess.run(command, env=env, capture_output=True, timeout=timeout)
    require(result.returncode == 0, 'Docker/Compose operation failed; private diagnostics withheld')
    return result.stdout


def docker_prefix(command):
    return command[:command.index('compose')]


def compose_model(command, env):
    return json.loads(command_output(command + ['config', '--format', 'json'], env))


def assert_image_only(before, after, tag):
    expected = copy.deepcopy(before)
    expected['services'][APP]['image'] = tag
    require(after == expected, 'Compose configuration changed beyond the application image')


def inspect_one(command, env, service):
    cid = command_output(command + ['ps', '-q', service], env).decode().split()
    require(len(cid) == 1, 'ambiguous service identity')
    data = json.loads(command_output(docker_prefix(command) + ['inspect', cid[0]], env))
    require(len(data) == 1, 'ambiguous container inspection')
    row = data[0]
    require(row['Config']['Labels'].get('com.docker.compose.service') == service,
            'container service label mismatch')
    return row


def image_id(command, env, reference):
    raw = command_output(docker_prefix(command) + ['image', 'inspect', '--format', '{{.Id}}', reference], env)
    digest = raw.decode().strip()
    require(re.fullmatch(r'sha256:[a-f0-9]{64}', digest), 'invalid image identity')
    return digest


def config_hash(command, env, service):
    fields = command_output(command + ['config', '--hash', service], env).decode().split()
    require(len(fields) == 2 and fields[0] == service and re.fullmatch(r'[a-f0-9]{64}', fields[1]),
            'unexpected Compose configuration hash')
    return fields[1]


def persisted_mounts(row):
    return sorted((m['Type'], m['Source'], m['Destination'], m['RW'])
                  for m in row.get('Mounts', []) if m['Type'] in ('volume', 'bind'))


def network_ids(row):
    return {k: v['NetworkID'] for k, v in row['NetworkSettings']['Networks'].items()}


def database_signature(row):
    return row['Id'], row['Image'], row['State']['StartedAt'], persisted_mounts(row), network_ids(row)


def healthy(row):
    return row['State']['Running'] is True and row['State'].get('Health', {}).get('Status') == 'healthy'


def runtime_contract(row):
    cfg = row['Config']
    host = row['HostConfig']
    # Values stay private and are used only for equality, never emitted.
    return (cfg['User'], sorted(cfg['Env']), cfg['Entrypoint'], cfg['Cmd'], cfg['WorkingDir'],
            cfg['Healthcheck'], host['ReadonlyRootfs'], host['CapDrop'], host['CapAdd'],
            host['SecurityOpt'], host['Memory'], host['NanoCpus'], host['PortBindings'],
            host['RestartPolicy'], host['Tmpfs'], persisted_mounts(row), network_ids(row))


def capture_baseline(command, env, project, expected_image):
    model = compose_model(command, env)
    require(model['name'] == project, 'unexpected Compose project')
    rows = {service: inspect_one(command, env, service) for service in (APP, DB)}
    for service, row in rows.items():
        require(row['Config']['Labels'].get('com.docker.compose.project') == project,
                'project label mismatch')
        require(healthy(row), 'service is not healthy')
        require(row['Config']['Labels'].get('com.docker.compose.config-hash') ==
                config_hash(command, env, service), 'live Compose configuration mismatch')
        require(image_id(command, env, model['services'][service]['image']) == row['Image'],
                'configured image differs from live image')
    require(rows[APP]['Image'] == expected_image, 'live application image changed')
    require(rows[APP]['HostConfig']['ReadonlyRootfs'] is True, 'unexpected writable application root')
    require(any(m[2] == '/srv/app/data' for m in persisted_mounts(rows[APP])), 'persistent app data missing')
    return model, rows[APP], rows[DB]


def override_command(command, env, model, tag, path):
    path.write_text(json.dumps({'services': {APP: {'image': tag}}}) + '\n')
    path.chmod(0o600)
    candidate = command + ['-f', str(path)]
    assert_image_only(model, compose_model(candidate, env), tag)
    return candidate


def wait_for_runtime(command, env, expected_image, previous_app, previous_db):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        require(database_signature(inspect_one(command, env, DB)) == database_signature(previous_db),
                'database identity changed')
        try:
            current = inspect_one(command, env, APP)
        except RuntimeError:
            time.sleep(1)
            continue
        if healthy(current):
            require(current['Image'] == expected_image, 'unexpected application image')
            require(current['Id'] != previous_app['Id'], 'application was not recreated')
            require(runtime_contract(current) == runtime_contract(previous_app), 'runtime configuration changed')
            require(current['Config']['Labels'].get('com.docker.compose.config-hash') ==
                    config_hash(command, env, APP), 'recreated configuration mismatch')
            return current
        time.sleep(1)
    raise RuntimeError('application readiness timeout')


def recreate_application(command, env):
    command_output(command + ['up', '-d', '--no-build', '--no-deps', '--pull', 'never',
                              '--force-recreate', APP], env, timeout=180)


def switch_image(command, candidate, env, project, previous_image, target_image, expected_model,
                 baseline_app, baseline_db):
    """Switch only the application, then restore the old image on a failed check."""
    model, app, db = capture_baseline(command, env, project, previous_image)
    require(model == expected_model and app['Id'] == baseline_app['Id'] and
            database_signature(db) == database_signature(baseline_db),
            'runtime changed after preflight')
    candidate_model = compose_model(candidate, env)
    tag = candidate_model['services'][APP]['image']
    assert_image_only(model, candidate_model, tag)
    require(image_id(candidate, env, tag) == target_image, 'candidate tag changed')
    old_tag = model['services'][APP]['image']
    require(image_id(command, env, old_tag) == previous_image, 'rollback image unavailable')
    try:
        recreate_application(candidate, env)
        current = wait_for_runtime(candidate, env, target_image, app, db)
    except Exception as failure:
        # Never touch the database or restore a historical dump as image rollback.
        require(database_signature(inspect_one(command, env, DB)) == database_signature(db),
                'ROLLBACK_BLOCKED: database identity changed')
        require(image_id(command, env, old_tag) == previous_image, 'ROLLBACK_BLOCKED: old tag changed')
        require(compose_model(command, env) == model, 'ROLLBACK_BLOCKED: original configuration changed')
        recreate_application(command, env)
        wait_for_runtime(command, env, previous_image, app, db)
        raise RuntimeError('ROLLOUT_FAILED_ROLLBACK_VERIFIED') from failure
    return current


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compose-file', type=Path, action='append', required=True)
    parser.add_argument('--env-file', type=Path, required=True)
    parser.add_argument('--project-directory', type=Path, required=True)
    parser.add_argument('--expected-current-image', required=True)
    parser.add_argument('--qualification-run', type=int, required=True)
    parser.add_argument('--notification-run', type=int, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--approve-exact-image-promotion', action='store_true',
                        help='Owner approval of exact tested image; not a reproducible-build claim')
    a = parser.parse_args()
    require(not a.apply or a.approve_exact_image_promotion, 'explicit owner approval required')
    require(not os.environ.get('DOCKER_CONTEXT') and
            os.environ.get('DOCKER_HOST', 'unix:///var/run/docker.sock') == 'unix:///var/run/docker.sock',
            'local Docker socket required')
    require(re.fullmatch(r'sha256:[a-f0-9]{64}', a.expected_current_image), 'invalid old image')
    out = a.out.resolve()
    require(out.parent.is_dir() and not out.exists() and not out.is_relative_to(ROOT),
            'new private output directory outside source required')
    paths = [p.resolve(strict=True) for p in a.compose_file]
    envfile = a.env_file.resolve(strict=True)
    require(envfile.is_file() and envfile.stat().st_mode & 0o077 == 0, 'private env-file required')
    project_dir = a.project_directory.resolve(strict=True)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(('DOCKER_', 'COMPOSE_', 'LEAFREEF_', 'POSTGRES_', 'ADMIN_', 'PUBLIC_URL', 'MOYASAR_'))}
    command = ['docker', '--host', 'unix:///var/run/docker.sock', 'compose',
               '--project-directory', str(project_dir), '--env-file', str(envfile), '-p', PRODUCTION]
    for path in paths:
        command.extend(['-f', str(path)])
    # Single owner-side rollout process; this does not stop normal order writes.
    with (Path.home() / '.leafreef-rollout.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        model, app, db = capture_baseline(command, env, PRODUCTION, a.expected_current_image)
        labels = app['Config']['Labels']
        require([Path(p).resolve() for p in labels['com.docker.compose.project.config_files'].split(',')] == paths,
                'Compose file chain differs from live deployment')
        require(Path(labels['com.docker.compose.project.working_dir']).resolve() == project_dir,
                'Compose project directory differs from live deployment')
        app_env = backup.environment(app)
        require(app_env.get('LEAFREEF_DB_BACKEND') == 'postgres-manual' and
                app_env.get('LEAFREEF_ALLOW_LIVE_PAYMENTS', '0') != '1' and
                not app_env.get('MOYASAR_SECRET_KEY') and
                app_env.get('LEAFREEF_WHATSAPP_NOTIFY_ENABLED', '0') != '1',
                'manual runtime or payment/notification gates differ')
        source = eb.source_identity(ROOT)
        filesystem = compute_fingerprint(ROOT)
        require(filesystem['fingerprint'] == source['fingerprint'] and
                filesystem['fileCount'] == source['fileCount'], 'checkout not clean')
        # Owner-side exact source, all CI evidence, archive digest and imported image checks.
        out.mkdir(mode=0o700)
        download_and_verify(ROOT, out / 'qualified', a.qualification_run, a.notification_run, load=True)
        review = json.loads((out / 'qualified' / 'promotion-review.json').read_text())
        require(review['source'] == source and review['loaded'] is True, 'promotion not verified')
        target = review['localImageId']
        require(isinstance(target, str) and re.fullmatch(r'sha256:[a-f0-9]{64}', target),
                'verified local image identity missing')
        require(target != a.expected_current_image, 'candidate is already deployed')
        candidate = override_command(command, env, model, review['tag'], out / 'qualified-image.override.json')
        require(image_id(candidate, env, review['tag']) == target, 'candidate image ID differs')
        report = {'status': 'ROLLOUT_PLAN_VERIFIED', 'source': source, 'oldImage': a.expected_current_image,
                  'candidateImage': target, 'qualifiedConfigImage': review['imageId'], 'candidateTag': review['tag'],
                  'override': str(out / 'qualified-image.override.json'), 'deployed': False}
        (out / 'rollout-report.json').write_text(json.dumps(report, indent=2) + '\n')
        if a.apply:
            # No old-volume restoration, database upgrade, or notification/payment activation.
            verified = backup.prepare(app['Id'], PRODUCTION, a.expected_current_image, out / 'backups')
            require(verified['status'] == 'PASS', 'fresh backup/restore not verified')
            report['backupDirectory'] = verified['backup_directory']
            prefix = f'repos/{eb.REPOSITORY}'
            require(eb.api(prefix + '/branches/main')['commit']['sha'] == source['commit'],
                    'main changed after image verification')
            try:
                current = switch_image(command, candidate, env, PRODUCTION, a.expected_current_image,
                                       target, model, app, db)
            except Exception as failure:
                report['status'] = 'ROLLOUT_BLOCKED_OR_FAILED'
                if str(failure) == 'ROLLOUT_FAILED_ROLLBACK_VERIFIED':
                    report['status'] = str(failure)
                (out / 'rollout-report.json').write_text(json.dumps(report, indent=2) + '\n')
                raise
            report.update(status='ROLLOUT_PASS', deployed=True, containerId=current['Id'])
            (out / 'rollout-report.json').write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
