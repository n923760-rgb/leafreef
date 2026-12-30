"""Static ops-template guarantees (PR5): rotation, Caddy, Docker, gates.

Text-level checks only — no containers are started and no live config is
touched. They exist so the templates cannot silently drift apart.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return (ROOT / name).read_text(encoding='utf-8')


def test_base_compose_services_have_bounded_log_rotation():
    for name, services in (('compose.yaml', 1), ('compose.preview.yaml', 1),
                           ('compose.postgres.preview.yaml', 2)):
        text = read(name)
        assert text.count('driver: json-file') == services, name
        assert text.count('max-size: "10m"') == services, name
        assert text.count('max-file: "3"') == services, name


def test_base_compose_has_shallow_healthcheck():
    probe = [line for line in read('compose.yaml').splitlines()
             if 'urlopen' in line]
    assert probe and '/api/health' in probe[0]
    assert '/api/health/deep' not in probe[0]


def test_caddy_template_caps_body_without_duplicating_app_headers():
    for name in ('Caddy.example', 'deploy/Caddyfile.preview.example'):
        text = read(name)
        assert 'max_size 4MB' in text, name
        assert 'Permissions-Policy' in text, name
        assert 'health_uri /api/health' in text, name
        # App owns these; no active (non-comment) proxy line may re-set
        # them or enforce a proxy CSP.
        active = [line for line in text.splitlines()
                  if not line.lstrip().startswith('#')]
        for header in ('Content-Security-Policy', 'Strict-Transport-Security',
                       'X-Frame-Options', 'X-Content-Type-Options'):
            assert not any(header in line for line in active), (name, header)


def test_both_dockerfiles_pin_the_same_base_digest():
    digests = []
    for name in ('Dockerfile', 'Dockerfile.postgres-preview'):
        match = re.search(r'^ARG PYTHON_BASE_IMAGE=\S+@(sha256:[0-9a-f]{64})$',
                          read(name), re.M)
        assert match, name + ' base image must be digest-pinned'
        digests.append(match.group(1))
    assert digests[0] == digests[1]


def test_legacy_dockerfile_is_labelled_non_qualified():
    assert 'NOT the qualified production image' in read('Dockerfile')


def test_backup_automation_ships_disabled():
    env = read('deploy/offsite-backup.env.example')
    assert 'LEAFREEF_BACKUP_ENABLED=0' in env
    assert 'LEAFREEF_BACKUP_ENABLED=1' not in env
    for name in ('deploy/leafreef-offsite-backup.service.example',
                 'deploy/leafreef-offsite-backup.timer.example'):
        assert 'TEMPLATE ONLY' in read(name), name
    # No installable (non-.example) backup units in the repo.
    assert not (ROOT / 'deploy/leafreef-offsite-backup.service').exists()
    assert not (ROOT / 'deploy/leafreef-offsite-backup.timer').exists()


def test_operations_index_links_every_arabic_doc():
    index = read('docs/OPERATIONS_AR.md')
    for path in list(ROOT.glob('*_AR.md')) + list((ROOT / 'deploy').glob('*_AR.md')):
        assert path.name in index, path.name + ' missing from operations index'
