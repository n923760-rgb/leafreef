"""Shared fixtures for the release identity test suite (stdlib only)."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

RELEASE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = RELEASE_DIR.parent
sys.path.insert(0, str(RELEASE_DIR))

from source_fingerprint import compute_fingerprint  # noqa: E402

DOCKERFILE = """\
# fixture
ARG PYTHON_BASE_IMAGE=python:3.12-slim
FROM ${PYTHON_BASE_IMAGE}
ARG PYTHON_BASE_IMAGE
WORKDIR /srv/app
COPY app ./app
"""

BLOCKER_CATEGORIES = (
    ("BLK-DIGEST-BASE", "base-image-identity"),
    ("BLK-DIGEST-REGISTRY", "registry-digest"),
    ("BLK-IMAGE-ID", "local-image-identity"),
    ("BLK-VERSION-TAG", "version-identity"),
    ("BLK-LOCK-RUNTIME", "dependency-lock-runtime"),
    ("BLK-LOCK-DEV", "dependency-lock-dev"),
    ("BLK-LOCK-TEST", "dependency-lock-test"),
    ("BLK-EVIDENCE-AGGREGATION", "evidence-aggregation"),
    ("BLK-NO-REPRO-CLAIM", "reproducibility"),
)


def write_json(path: Path, payload) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def make_fixture(root: Path) -> Path:
    """Create a minimal repository tree that satisfies the manifest contract."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "Dockerfile").write_text(DOCKERFILE, encoding="utf-8")
    (root / ".dockerignore").write_text(".git\n__pycache__\n", encoding="utf-8")
    shutil.copy(REPO_ROOT / "requirements.txt", root / "requirements.txt")
    shutil.copy(REPO_ROOT / "requirements-postgres-preview.txt",
                root / "requirements-postgres-preview.txt")
    shutil.copy(REPO_ROOT / "requirements-migration-test.txt", root / "requirements-migration-test.txt")
    (root / "app").mkdir(exist_ok=True)
    (root / "app" / "main.py").write_text("app = object()\n", encoding="utf-8")
    for name in ("runtime", "dev", "test"):
        target = root / "release" / "locks" / f"{name}-lock.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / "release" / "locks" / f"{name}-lock.json", target)
    for name in ("runtime-postgres-linux-amd64.txt", "dev-linux-amd64.txt", "test-linux-amd64.txt", "dev-wheel-evidence.json", "test-wheel-evidence.json"):
        shutil.copy(REPO_ROOT / "release/locks" / name, root / "release/locks" / name)
    write_json(
        root / "release" / "blockers.json",
        {
            "blockersVersion": "leafreef-release-blockers/1",
            "blockers": [
                {
                    "id": blocker_id,
                    "category": category,
                    "severity": "high",
                    "impact": f"fixture blocker {blocker_id}",
                    "blockedEvidence": ["fixture"],
                    "resolution": "fixture",
                    "claimsReproducible": False,
                }
                for blocker_id, category in BLOCKER_CATEGORIES
            ],
        },
    )
    return root


def manifest_for(root: Path, **overrides):
    from generate_release_manifest import build_manifest

    options = dict(
        version="7.1.0",
        tag=None,
        channel="candidate",
        commit="c5a09ab5fddfc3764790787074beaa9900321589",
        tree="24db73a80c4901d7a5826f776f819b3b154c645a",
        commit_source="declared",
        platform="linux/amd64",
        image_tag="leafreef-app:ci",
        local_image_id=None,
        registry_digest=None,
        base_image_digest=None,
        generated_at="2026-12-01T00:00:00Z",
        junit_dirs=(),
        dockerfile_path="Dockerfile",
    )
    options.update(overrides)
    return build_manifest(root, **options)


def write_manifest(root: Path, manifest, relative="release/evidence/release-manifest.json") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    from generate_release_manifest import dump_manifest

    path.write_text(dump_manifest(manifest), encoding="utf-8")
    return path


def junit(path: Path, suite: str, total: int, *, failures=0, skipped=0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    cases = []
    for index in range(total):
        body = ""
        if index < failures:
            body = '<failure message="boom">trace</failure>'
        elif index < failures + skipped:
            body = '<skipped message="not installed"/>'
        cases.append(f'<testcase classname="t.{suite}" name="case_{index}">{body}</testcase>')
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<testsuite name="{suite}" tests="{total}" failures="{failures}" errors="0" '
        f'skipped="{skipped}">' + "".join(cases) + "</testsuite>\n"
    )
    path.write_text(xml, encoding="utf-8")
    return path


def fingerprint(root: Path, excludes=()):
    return compute_fingerprint(root, tuple(excludes))
