#!/usr/bin/env python3
"""Generate the machine-readable release manifest (``leafreef.release-manifest/1``).

The generator never resolves dependencies and never invents an image digest:
every unavailable identity field is written as ``null`` and paired with a blocker
from ``release/blockers.json``. Determinism: the same inputs produce byte-identical
output; ``--generated-at`` (or ``SOURCE_DATE_EPOCH``) is required.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from source_fingerprint import ALGORITHM, compute_fingerprint  # noqa: E402
from test_lock import check_python
from schema_contract import schema_violations  # noqa: E402

MANIFEST_SCHEMA_VERSION = "leafreef.release-manifest/1"
LOCK_FORMATS = {
    "runtime": "leafreef-lock/runtime/1",
    "dev": "leafreef-lock/dev/1",
    "test": "leafreef-lock/test/1",
}
LOCK_PATHS = {
    "runtime": "release/locks/runtime-lock.json",
    "dev": "release/locks/dev-lock.json",
    "test": "release/locks/test-lock.json",
}
REQUIRED_SUITES = ("python", "node", "native-postgres", "container", "backup", "browser", "identity", "notification", "ops", "notification-browser")
JUNIT_TO_SUITE = {
    "python-results.xml": "python",
    "node-results.xml": "node",
    "native-results.xml": "native-postgres",
    "container-results.xml": "container",
    "backup-results.xml": "backup",
    "browser-results.xml": "browser",
    "identity-results.xml": "identity",
    "notification-results.xml": "notification",
    "ops-results.xml": "ops",
    "notification-browser-results.xml": "notification-browser",
}
BASE_IMAGE_ARG = re.compile(r"^ARG\s+PYTHON_BASE_IMAGE=(\S+)\s*$", re.MULTILINE)


class ManifestError(RuntimeError):
    """Raised when the manifest cannot be produced truthfully."""


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalize_digest(value):
    """Accept a bare 64-hex image id or a ``sha256:`` prefixed digest."""
    if value is None:
        return None
    raw = value.strip()
    if not raw:
        return None
    if raw.startswith("sha256:"):
        body = raw[len("sha256:"):]
    else:
        body = raw
    if not re.fullmatch(r"[0-9a-f]{64}", body):
        raise ManifestError(f"not a sha256 image identity: {value!r}")
    return f"sha256:{body}"


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ManifestError(f"cannot read {path}: {error}") from error


def lock_entry_count(lock: dict) -> int:
    if lock["dependencyClass"] == "test" and lock.get("resolutionModel") != "shared-python-lock":
        return sum(len(suite.get("packages", [])) for suite in lock["suites"])
    return len(lock.get("dependencies", []))


def collect_locks(root: Path) -> dict:
    locks = {}
    for dependency_class, relative in LOCK_PATHS.items():
        path = root / relative
        if not path.is_file():
            raise ManifestError(f"missing required lock file: {relative}")
        lock = read_json(path)
        expected_format = LOCK_FORMATS[dependency_class]
        if lock.get("lockFormat") != expected_format:
            raise ManifestError(
                f"{relative}: lockFormat must be {expected_format!r}, got {lock.get('lockFormat')!r}"
            )
        if lock.get("dependencyClass") != dependency_class:
            raise ManifestError(f"{relative}: dependencyClass must be {dependency_class!r}")
        if not isinstance(lock.get("complete"), bool):
            raise ManifestError(f"{relative}: boolean 'complete' flag is required")
        if dependency_class in ("dev", "test") and "pythonClosure" in lock:
            try:
                check_python(root, dependency_class, lock)
            except (ValueError, OSError, KeyError, TypeError) as exc:
                raise ManifestError(f"{relative}: Python lock evidence invalid") from exc
        if lock["complete"]:
            raise ManifestError(
                f"{relative}: a complete lock must be produced by an authoritative resolver; "
                "this candidate may not declare a lock complete"
            )
        locks[dependency_class] = {
            "path": relative,
            "sha256": sha256_file(path),
            "lockFormat": lock["lockFormat"],
            "complete": lock["complete"],
            "entryCount": lock_entry_count(lock),
        }
    return locks


def parse_junit(path: Path, suite: str) -> dict:
    try:
        tree = ET.parse(path)
    except ET.ParseError as error:
        raise ManifestError(f"invalid JUnit {path.name}: {error}") from error
    cases = tree.findall(".//testcase")
    return {
        "suite": suite,
        "file": path.name,
        "sha256": sha256_file(path),
        "cases": len(cases),
        "skipped": sum(1 for case in cases if case.find("skipped") is not None),
        "failures": sum(1 for case in cases if case.find("failure") is not None),
        "errors": sum(1 for case in cases if case.find("error") is not None),
    }


def collect_evidence(junit_dirs) -> dict:
    found = {}
    for directory in junit_dirs:
        folder = Path(directory)
        if not folder.exists():
            raise ManifestError(f"junit directory does not exist: {folder}")
        for path in sorted(folder.glob("*.xml")):
            suite = JUNIT_TO_SUITE.get(path.name)
            if suite is None:
                raise ManifestError(f"unmapped JUnit file (refusing to guess suite): {path}")
            if suite in found:
                raise ManifestError(f"duplicate JUnit evidence for suite {suite!r}")
            found[suite] = parse_junit(path, suite)
    suites = [found[name] for name in REQUIRED_SUITES if name in found]
    unverified = [
        {
            "suite": name,
            "reason": "JUnit not aggregated in this invocation "
                      "(artifact produced by a separate CI job)",
        }
        for name in REQUIRED_SUITES
        if name not in found
    ]
    return {
        "completeness": "complete" if not unverified else "partial",
        "requiredSuites": list(REQUIRED_SUITES),
        "suites": suites,
        "unverifiedSuites": unverified,
    }


def dockerfile_base_image(dockerfile: Path) -> str:
    text = dockerfile.read_text(encoding="utf-8")
    match = BASE_IMAGE_ARG.search(text)
    if not match:
        raise ManifestError(
            f"{dockerfile.name}: ARG PYTHON_BASE_IMAGE=<reference> is required to record base image identity"
        )
    return match.group(1)


def load_blockers(root: Path) -> dict:
    payload = read_json(root / "release/blockers.json")
    return {item["id"]: item for item in payload["blockers"]}


def select_blockers(blockers: dict, needed_categories) -> list:
    selected = []
    for blocker in blockers.values():
        if blocker["category"] in needed_categories:
            selected.append(
                {"id": blocker["id"], "category": blocker["category"], "impact": blocker["impact"]}
            )
    return sorted(selected, key=lambda item: item["id"])


def build_manifest(
    root,
    *,
    version,
    tag,
    channel,
    commit,
    tree,
    commit_source,
    platform,
    image_tag,
    local_image_id,
    registry_digest,
    base_image_digest,
    run_id=None,
    run_url=None,
    junit_dirs=(),
    generated_at=None,
    extra_excluded_prefixes=(),
    dockerfile_path="Dockerfile.postgres-preview",
):
    root = Path(root).resolve()
    stamp = generated_at or os.environ.get("SOURCE_DATE_EPOCH")
    if not stamp:
        raise ManifestError("--generated-at or SOURCE_DATE_EPOCH is required for determinism")
    if stamp.isdigit():
        stamp = datetime.fromtimestamp(int(stamp), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamp):
        raise ManifestError(f"generated-at must be RFC3339 UTC (YYYY-MM-DDTHH:MM:SSZ): {stamp!r}")

    if dockerfile_path not in ("Dockerfile", "Dockerfile.postgres-preview"):
        raise ManifestError("unsupported Dockerfile path")
    dockerfile = root / dockerfile_path
    dockerignore = root / ".dockerignore"
    base_reference = dockerfile_base_image(dockerfile)
    local_id = normalize_digest(local_image_id)
    registry = normalize_digest(registry_digest)
    base_digest = normalize_digest(base_image_digest)
    if "@sha256:" in base_reference:
        declared_digest = normalize_digest(base_reference.rsplit("@", 1)[1])
        if base_digest is not None and base_digest != declared_digest:
            raise ManifestError("base digest differs from Dockerfile pin")
        base_digest = declared_digest

    fingerprint = compute_fingerprint(root, tuple(extra_excluded_prefixes))
    locks = collect_locks(root)
    evidence = collect_evidence(junit_dirs)
    blockers = load_blockers(root)

    identity_complete = all((base_digest, local_id, registry, tag)) and commit != "unknown" and tree != "unknown"
    dependencies_complete = all(lock["complete"] for lock in locks.values())
    # Having locks and identities does not prove two independent builds agree.
    claimed = False

    needed_categories = set()
    if base_digest is None:
        needed_categories.add("base-image-identity")
    if local_id is None:
        needed_categories.add("local-image-identity")
    if registry is None:
        needed_categories.add("registry-digest")
    if tag is None:
        needed_categories.add("version-identity")
    if not locks["runtime"]["complete"]:
        needed_categories.add("dependency-lock-runtime")
    if not locks["dev"]["complete"]:
        needed_categories.add("dependency-lock-dev")
    if not locks["test"]["complete"]:
        needed_categories.add("dependency-lock-test")
    if evidence["completeness"] != "complete":
        needed_categories.add("evidence-aggregation")
    if not claimed:
        needed_categories.add("reproducibility")

    manifest = {
        "schemaVersion": MANIFEST_SCHEMA_VERSION,
        "generatedAt": stamp,
        "release": {
            "version": version,
            "tag": tag,
            "tagStatus": "released" if tag else "unreleased",
            "channel": channel,
        },
        "source": {
            "commit": commit,
            "tree": tree,
            "commitSource": commit_source,
            "fingerprintAlgorithm": ALGORITHM,
            "fileCount": fingerprint["fileCount"],
            "fingerprint": fingerprint["fingerprint"],
            "excludes": fingerprint["excludes"],
        },
        "build": {
            "strategy": "build-once",
            "dockerfile": {"path": dockerfile_path, "sha256": sha256_file(dockerfile)},
            "dockerignore": (
                {"path": ".dockerignore", "sha256": sha256_file(dockerignore)}
                if dockerignore.is_file()
                else None
            ),
            "baseImage": {
                "reference": base_reference,
                "digest": base_digest,
                "identityStatus": "pinned" if base_digest else "unpinned",
                "platform": platform,
            },
            "platform": platform,
            "imageTag": image_tag,
            "localImageId": local_id,
            "registryDigest": registry,
            "buildArgs": {
                "PYTHON_BASE_IMAGE": base_reference,
                "SOURCE_COMMIT": commit,
                "SOURCE_TREE": tree,
                "RELEASE_VERSION": version,
            },
        },
        "dependencies": locks,
        "evidence": {
            "completeness": evidence["completeness"],
            "requiredSuites": evidence["requiredSuites"],
            "runId": run_id,
            "runUrl": run_url,
            "suites": evidence["suites"],
            "unverifiedSuites": evidence["unverifiedSuites"],
        },
        "status": {
            "identity": "complete" if identity_complete else "incomplete",
            "dependencies": "complete" if dependencies_complete else "incomplete",
            "reproducibility": "claimed" if claimed else "not-claimed",
        },
        "blockers": select_blockers(blockers, needed_categories),
        "notes": [
            "لا تُختلق قيم غير متاحة: أي حقل null مرافق لمانع صريح.",
            "البصمة تستثني مجلد الأدلة لتجنّب hash دائري للملف نفسه.",
        ],
    }
    violations = schema_violations(manifest)
    if violations:
        raise ManifestError("; ".join(violations))
    return manifest


def dump_manifest(manifest: dict) -> str:
    return json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate a deterministic release manifest.")
    parser.add_argument("--root", default=".", help="repository root (default: .)")
    parser.add_argument("--version", required=True)
    parser.add_argument("--tag", default=None)
    parser.add_argument("--channel", default="candidate")
    parser.add_argument("--commit", default="unknown")
    parser.add_argument("--tree", default="unknown")
    parser.add_argument("--commit-source", default="declared",
                        choices=["git", "ci", "declared", "unknown"])
    parser.add_argument("--platform", default="linux/amd64")
    parser.add_argument("--image-tag", default="leafreef-postgres-preview:ci")
    parser.add_argument("--dockerfile", choices=["Dockerfile", "Dockerfile.postgres-preview"], default="Dockerfile.postgres-preview")
    parser.add_argument("--local-image-id", default=None)
    parser.add_argument("--registry-digest", default=None)
    parser.add_argument("--base-image-digest", default=None)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--run-url", default=None)
    parser.add_argument("--junit-dir", action="append", default=[],
                        help="directory holding sanitized JUnit files (repeatable)")
    parser.add_argument("--generated-at", default=None)
    parser.add_argument("--exclude-prefix", action="append", default=[])
    parser.add_argument("--out", default="-", help="output path, or - for stdout")
    parser.add_argument("--files", action="store_true",
                        help="also write <out>.inventory.json with the per-file inventory")
    args = parser.parse_args(argv)
    try:
        manifest = build_manifest(
            args.root,
            version=args.version,
            tag=args.tag,
            channel=args.channel,
            commit=args.commit,
            tree=args.tree,
            commit_source=args.commit_source,
            platform=args.platform,
            image_tag=args.image_tag,
            local_image_id=args.local_image_id,
            registry_digest=args.registry_digest,
            base_image_digest=args.base_image_digest,
            run_id=args.run_id,
            run_url=args.run_url,
            junit_dirs=tuple(args.junit_dir),
            generated_at=args.generated_at,
            extra_excluded_prefixes=tuple(args.exclude_prefix),
            dockerfile_path=args.dockerfile,
        )
        text = dump_manifest(manifest)
    except ManifestError as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    if args.out == "-":
        sys.stdout.write(text)
    else:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"wrote {out}")
    if args.files and args.out != "-":
        inventory = compute_fingerprint(Path(args.root), tuple(args.exclude_prefix), with_files=True)
        Path(f"{args.out}.inventory.json").write_text(
            json.dumps(inventory, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
