#!/usr/bin/env python3
"""Fail-closed validator for ``leafreef.release-manifest/1``.

Modes
-----
``record``  structural, security, hash-graph and honesty checks (default).
``ci``      ``record`` plus the evidence this job owns must be real and green.
``release`` ``ci`` plus a complete identity, complete locks and a complete
            seven-suite evidence set. Used as the release gate.

The validator never resolves dependencies and never fetches digests: it only
accepts what the manifest can prove from files on disk.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from redaction import FORBIDDEN_FIELD_NAMES, SECRET_PATTERNS  # noqa: E402
from source_fingerprint import ALGORITHM, compute_fingerprint  # noqa: E402
from test_lock import check_python
from schema_contract import schema_violations  # noqa: E402

SCHEMA_VERSION = "leafreef.release-manifest/1"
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
LOCK_REQUIRED_KEYS = {
    "runtime": ("lockFormat", "dependencyClass", "complete", "installMode", "inputs", "dependencies"),
    "dev": ("lockFormat", "dependencyClass", "complete", "shipsInImage", "toolchain", "dependencies"),
    "test": ("lockFormat", "dependencyClass", "complete", "resolutionModel", "suites"),
}
from generate_release_manifest import REQUIRED_SUITES, JUNIT_TO_SUITE, parse_junit  # noqa: E402
SUITE_CASE_GATES = {"native-postgres": 78, "container": 1, "backup": 1, "browser": 4,
                    "notification": 15, "ops": 13, "notification-browser": 1}
# Suites whose value depends on zero skips. The python/node suites keep their
# existing environment-gated skips (database/browser), which stay visible in the
# JUnit rather than being hidden.
SKIP_STRICT_SUITES = frozenset(set(REQUIRED_SUITES) - {"python", "node"})
SHA256 = re.compile(r"^[0-9a-f]{64}$")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
FORBIDDEN_KEYS = FORBIDDEN_FIELD_NAMES
SECRET_VALUE_PATTERNS = SECRET_PATTERNS
SELF_REFERENCE_KEYS = frozenset(
    {"manifest", "manifestsha256", "manifestdigest", "manifestsource", "selfhash",
     "selfsha256", "selfreference"}
)


class Report:
    def __init__(self):
        self.violations = []

    def fail(self, code, message):
        self.violations.append({"code": code, "message": message})

    @property
    def ok(self):
        return not self.violations

    def dump(self):
        for violation in self.violations:
            print(f"FAIL {violation['code']}: {violation['message']}")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def walk_strings(node, path=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from walk_strings(value, f"{path}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk_strings(value, f"{path}/{index}")
    elif isinstance(node, str):
        yield path, node


def walk_keys(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from walk_keys(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk_keys(value)


def scan_for_secrets(manifest, report):
    for key in walk_keys(manifest):
        if key.lower() in FORBIDDEN_KEYS:
            report.fail("V030", f"forbidden field name {key!r}: manifests must not carry credentials or customer data")
    for path, value in walk_strings(manifest):
        for pattern, label in SECRET_VALUE_PATTERNS:
            # Typed hash fields are independently recomputed and checked below.
            # Their hexadecimal digits can coincidentally contain a phone-shaped substring.
            leaf = path.rsplit('/', 1)[-1].lower()
            if label == 'phone number' and leaf in {'fingerprint', 'sha256', 'manifestsaha256'} and (
                SHA256.fullmatch(value) or DIGEST.fullmatch(value)
            ):
                continue
            if pattern.search(value):
                report.fail("V031", f"{path or '/'} looks like a {label}; refusing to certify a manifest that carries it")


def scan_self_references(manifest, manifest_sha, report):
    for key in walk_keys(manifest):
        normalized = re.sub(r"[^a-z0-9]", "", key.lower())
        if normalized in SELF_REFERENCE_KEYS:
            report.fail("V020", f"field {key!r} references the manifest itself (circular identity)")
    for path, value in walk_strings(manifest):
        if value == manifest_sha:
            report.fail("V020", f"{path or '/'} contains the manifest's own sha256 (self hash)")


def check_structure(manifest, report):
    if manifest.get("schemaVersion") != SCHEMA_VERSION:
        report.fail("V001", f"schemaVersion must be {SCHEMA_VERSION!r}")
        return
    for key in ("generatedAt", "release", "source", "build", "dependencies", "evidence", "status", "blockers"):
        if key not in manifest:
            report.fail("V002", f"missing required section {key!r}")
    if report.violations:
        return
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", manifest["generatedAt"]):
        report.fail("V003", "generatedAt must be RFC3339 UTC without offset")
    source = manifest["source"]
    if source.get("fingerprintAlgorithm") != ALGORITHM:
        report.fail("V004", f"fingerprintAlgorithm must be {ALGORITHM!r}")
    for field in ("fingerprint",):
        if not SHA256.fullmatch(str(source.get(field, ""))):
            report.fail("V005", f"source.{field} is not a sha256 hex digest")
    if not isinstance(source.get("fileCount"), int) or source["fileCount"] < 1:
        report.fail("V006", "source.fileCount must be a positive integer")
    if not source.get("excludes"):
        report.fail("V007", "source.excludes must list at least the evidence output prefix")
    build = manifest["build"]
    if build.get("strategy") != "build-once":
        report.fail("V008", "build.strategy must be 'build-once'")
    for field in ("localImageId", "registryDigest"):
        value = build.get(field)
        if value is not None and not DIGEST.fullmatch(str(value)):
            report.fail("V009", f"build.{field} must be null or sha256:<64 hex>")
    base = build.get("baseImage", {})
    if base.get("digest") is not None and not DIGEST.fullmatch(str(base.get("digest"))):
        report.fail("V009", "build.baseImage.digest must be null or sha256:<64 hex>")
    if base.get("digest") is None and base.get("identityStatus") == "pinned":
        report.fail("V042", "base image digest is null but identityStatus claims 'pinned'")
    if base.get("digest") and base.get("identityStatus") == "unpinned":
        report.fail("V042", "base image digest is present but identityStatus claims 'unpinned'")


def check_fingerprint(root, manifest, manifest_path, report):
    source = manifest["source"]
    excludes = tuple(source.get("excludes", ()))
    if excludes != ("release/evidence/",):
        report.fail("V011", "only the canonical release evidence prefix may be excluded from release source")
    try:
        record = compute_fingerprint(root, excludes)
    except Exception as error:  # fingerprint errors are always fatal
        report.fail("V010", f"cannot recompute source fingerprint: {error}")
        return
    if record["fileCount"] != source["fileCount"]:
        report.fail("V010", f"fileCount mismatch: manifest {source['fileCount']} vs tree {record['fileCount']}")
    if record["fingerprint"] != source["fingerprint"]:
        report.fail(
            "V010",
            "source fingerprint mismatch: manifest "
            f"{source['fingerprint'][:12]}… vs tree {record['fingerprint'][:12]}…; "
            "if the manifest lives inside the fingerprinted tree it must be excluded (circular hash)",
        )
    try:
        relative = Path(manifest_path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        relative = None
    if relative is not None:
        if not any(relative.startswith(prefix) for prefix in excludes):
            report.fail(
                "V022",
                f"manifest {relative!r} is inside the fingerprinted tree without exclusion: "
                "its own fingerprint would depend on itself",
            )


def check_files(root, manifest, report):
    build = manifest["build"]
    if build["dockerfile"]["path"] not in ("Dockerfile", "Dockerfile.postgres-preview"):
        report.fail("V040", "unsupported Dockerfile path")
        return
    dockerfile = root / build["dockerfile"]["path"]
    if not dockerfile.is_file():
        report.fail("V040", f"Dockerfile not found: {build['dockerfile']['path']}")
    elif sha256_file(dockerfile) != build["dockerfile"]["sha256"]:
        report.fail("V040", "Dockerfile sha256 does not match the manifest")
    else:
        text = dockerfile.read_text(encoding="utf-8")
        reference = build["baseImage"]["reference"]
        if "@sha256:" in reference and reference.rsplit("@", 1)[1] != build["baseImage"]["digest"]:
            report.fail("V043", "manifest base image digest differs from Dockerfile pin")
        if f"ARG PYTHON_BASE_IMAGE={reference}" not in text:
            report.fail("V043", "manifest base image reference is not the Dockerfile ARG default")
        if not re.search(r"(?m)^FROM\s+\$\{PYTHON_BASE_IMAGE\}", text):
            report.fail("V043", "Dockerfile must take its base image from ARG PYTHON_BASE_IMAGE")
    dockerignore = build.get("dockerignore")
    if dockerignore:
        if dockerignore["path"] != ".dockerignore":
            report.fail("V041", "unsupported dockerignore path")
            return
        path = root / dockerignore["path"]
        if not path.is_file():
            report.fail("V041", f".dockerignore not found: {dockerignore['path']}")
        elif sha256_file(path) != dockerignore["sha256"]:
            report.fail("V041", ".dockerignore sha256 does not match the manifest")


def check_lock_document(name, lock, report):
    required = LOCK_REQUIRED_KEYS[name]
    for key in required:
        if key not in lock:
            report.fail("V050", f"{LOCK_PATHS[name]}: missing required key {key!r} for {LOCK_FORMATS[name]}")
    if lock.get("lockFormat") != LOCK_FORMATS[name]:
        report.fail("V050", f"{LOCK_PATHS[name]}: lockFormat must be {LOCK_FORMATS[name]!r}")
    if lock.get("dependencyClass") != name:
        report.fail("V050", f"{LOCK_PATHS[name]}: dependencyClass must be {name!r}")
    if lock.get("complete") is False:
        if not lock.get("blockedReason"):
            report.fail("V051", f"{LOCK_PATHS[name]}: incomplete lock must state blockedReason")
        if not lock.get("blockedEvidence"):
            report.fail("V051", f"{LOCK_PATHS[name]}: incomplete lock must list blockedEvidence")
    if lock.get("complete") is True:
        dependencies = lock.get("dependencies", [])
        if name == "test" and lock.get("resolutionModel") != "shared-python-lock":
            dependencies = [pkg for suite in lock.get("suites", []) for pkg in suite.get("packages", [])]
        for entry in dependencies:
            if not entry.get("resolved"):
                report.fail("V052", f"{LOCK_PATHS[name]}: complete lock has unresolved entry {entry.get('name')!r}")
            if not entry.get("hashes"):
                report.fail("V052", f"{LOCK_PATHS[name]}: complete lock has an entry without hashes: {entry.get('name')!r}")


def check_locks(root, manifest, manifest_sha, report):
    dependencies = manifest["dependencies"]
    for name in ("runtime", "dev", "test"):
        reference = dependencies.get(name)
        if not isinstance(reference, dict):
            report.fail("V053", f"dependencies.{name} must be an object")
            continue
        if reference.get("path") != LOCK_PATHS[name]:
            report.fail("V054", f"dependencies.{name}: unsupported lock path")
            continue
        path = root / reference["path"]
        if not path.is_file():
            report.fail("V054", f"lock file missing: {reference.get('path')}")
            continue
        if sha256_file(path) != reference.get("sha256"):
            report.fail("V055", f"{reference.get('path')}: lock sha256 does not match the manifest")
        try:
            lock = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            report.fail("V056", f"{reference.get('path')}: invalid JSON ({error})")
            continue
        check_lock_document(name, lock, report)
        if name in ("dev", "test") and "pythonClosure" in lock:
            try:
                check_python(root, name, lock)
            except (ValueError, OSError, KeyError, TypeError):
                report.fail("V052", f"{name}: Python lock evidence invalid")
        if lock.get("lockFormat") != reference.get("lockFormat"):
            report.fail("V057", f"dependencies.{name}.lockFormat disagrees with the lock document")
        if bool(lock.get("complete")) != bool(reference.get("complete")):
            report.fail("V057", f"dependencies.{name}.complete disagrees with the lock document")
        # Circular identity: a lock may hash its inputs, never the manifest.
        for key in walk_keys(lock):
            if re.sub(r"[^a-z0-9]", "", key.lower()) in SELF_REFERENCE_KEYS:
                report.fail("V021", f"{reference.get('path')}: field {key!r} points back at the manifest (circular)")
        for value_path, value in walk_strings(lock):
            if value == manifest_sha:
                report.fail("V021", f"{reference.get('path')}{value_path}: contains the manifest hash (circular)")
        for entry in lock.get("inputs", []):
            raw_input = entry.get("path", "")
            if raw_input not in {"requirements.txt", "requirements-postgres-preview.txt", "requirements-migration-test.txt"}:
                report.fail("V058", "unsupported lock input path")
                continue
            input_path = root / raw_input
            if not input_path.is_file() or input_path.is_symlink():
                report.fail("V058", "lock input missing or non-regular")
            elif sha256_file(input_path) != entry.get("sha256"):
                report.fail("V058", f"{reference.get('path')}: input {raw_input} sha256 mismatch")


def check_status_honesty(manifest, report):
    build = manifest["build"]
    status = manifest["status"]
    identity_fields = (build.get("baseImage", {}).get("digest"),
                       build.get("localImageId"),
                       build.get("registryDigest"),
                       manifest["release"].get("tag"))
    complete_identity = all(identity_fields) and all(manifest["source"][field] != "unknown" for field in ("commit", "tree"))
    if complete_identity and status.get("identity") != "complete":
        report.fail("V060", "identity is complete but status.identity does not say 'complete'")
    if not complete_identity and status.get("identity") != "incomplete":
        report.fail("V060", "status.identity claims 'complete' while an identity field is null")
    locks_complete = all(bool(item.get("complete")) for item in manifest["dependencies"].values())
    if locks_complete and status.get("dependencies") != "complete":
        report.fail("V060", "locks are complete but status.dependencies does not say 'complete'")
    if not locks_complete and status.get("dependencies") != "incomplete":
        report.fail("V060", "status.dependencies claims 'complete' while a lock is incomplete")
    if status.get("reproducibility") == "claimed" and not (complete_identity and locks_complete):
        report.fail("V061", "reproducibility is claimed without complete identity and complete locks")
    if status.get("reproducibility") == "claimed":
        report.fail("V061", "independent build equivalence proof is not implemented; reproducibility must not be claimed")
    declared = manifest.get("blockers", [])
    if not declared:
        report.fail("V062", "an incomplete manifest must carry its blockers explicitly")
    for item in declared:
        if not re.fullmatch(r"BLK-[A-Z0-9-]{3,64}", str(item.get("id", ""))):
            report.fail("V062", f"invalid blocker id {item.get('id')!r}")
        if not item.get("category") or not item.get("impact"):
            report.fail("V062", f"blocker {item.get('id')!r} needs category and impact")
    categories = {item.get("category") for item in manifest.get("blockers", [])}
    expected = set()
    if not build.get("baseImage", {}).get("digest"):
        expected.add("base-image-identity")
    if not build.get("localImageId"):
        expected.add("local-image-identity")
    if not build.get("registryDigest"):
        expected.add("registry-digest")
    if not manifest["release"].get("tag"):
        expected.add("version-identity")
    if not manifest["dependencies"]["runtime"].get("complete"):
        expected.add("dependency-lock-runtime")
    missing = expected - categories
    if missing:
        report.fail("V063", f"missing blockers for unavailable identity: {', '.join(sorted(missing))}")


def check_evidence(manifest, mode, evidence_root, report):
    evidence = manifest["evidence"]
    suites = {item["suite"]: item for item in evidence["suites"]}
    if len(suites) != len(evidence["suites"]):
        report.fail("V070", "duplicate suite evidence entries")
    expected_coverage = set(evidence["requiredSuites"])
    if expected_coverage != set(REQUIRED_SUITES):
        report.fail("V070", "requiredSuites must be exactly the required qualification suites")
    if mode in ("ci", "release") and evidence_root is None:
        report.fail("V071", "evidence root is mandatory for CI/release verification")
    if evidence_root is not None:
        for item in evidence["suites"]:
            if JUNIT_TO_SUITE.get(item["file"]) != item["suite"]:
                report.fail("V071", "evidence file is not the canonical suite filename")
                continue
            path = evidence_root / item["file"]
            if path.is_symlink() or not path.is_file():
                report.fail("V071", f"declared JUnit missing or not regular: {item['file']}")
                continue
            try:
                actual = parse_junit(path, item["suite"])
            except (OSError, RuntimeError, ET.ParseError):
                report.fail("V071", "cannot read JUnit evidence")
                continue
            if actual != item:
                report.fail("V071", f"{item['file']}: digest or result counts disagree with the manifest")
            if actual["cases"] == 0 or actual["cases"] == actual["skipped"]:
                report.fail("V072", f"{item['suite']}: empty result set")
            gate = SUITE_CASE_GATES.get(item["suite"])
            if gate is not None and actual["cases"] != gate:
                report.fail("V072", f"{item['suite']}: expected {gate} executed cases, found {actual['cases']}")
            if item["suite"] in SKIP_STRICT_SUITES and actual["skipped"]:
                report.fail("V073", f"{item['suite']}: skipped cases are not acceptable evidence")
            if mode in ("ci", "release") and (actual["failures"] or actual["errors"]):
                report.fail("V077", f"{item['suite']}: actual JUnit contains failures/errors")
    for item in evidence["unverifiedSuites"]:
        if item["suite"] in suites:
            report.fail("V074", f"{item['suite']} is both verified and unverified")
        if not item.get("reason"):
            report.fail("V074", f"{item['suite']}: unverified suite needs a reason")
    unverified = [item["suite"] for item in evidence["unverifiedSuites"]]
    if len(set(unverified)) != len(unverified) or set(suites) | set(unverified) != set(REQUIRED_SUITES):
        report.fail("V074", "verified and unverified suites must partition the exact required set")
    declared_complete = evidence["completeness"] == "complete"
    if declared_complete and evidence["unverifiedSuites"]:
        report.fail("V075", "evidence claims complete while suites are unverified")
    if not declared_complete and not evidence["unverifiedSuites"]:
        report.fail("V075", "evidence claims partial while nothing is unverified")
    if mode in ("ci", "release"):
        for required in ("identity", "container", "backup"):
            if required not in suites:
                report.fail("V076", f"mode {mode}: suite {required!r} must be present in this artifact")
    if mode == "release":
        if manifest["build"]["dockerfile"]["path"] != "Dockerfile.postgres-preview":
            report.fail("V077", "mode release: must qualify the PostgreSQL production Dockerfile")
        if evidence["completeness"] != "complete":
            report.fail("V077", "mode release: evidence must be complete")
        for item in evidence["suites"]:
            if item["failures"] or item["errors"]:
                report.fail("V077", f"{item['suite']}: failures/errors present in a release manifest")
        if manifest["status"]["identity"] != "complete":
            report.fail("V077", "mode release: identity must be complete")
        if manifest["status"]["dependencies"] != "complete":
            report.fail("V077", "mode release: dependencies must be complete")
        if manifest["status"]["reproducibility"] != "claimed":
            report.fail("V077", "mode release: reproducibility evidence remains unavailable")


def validate(manifest_path, root=".", mode="record", evidence_root=None, report=None):
    report = report or Report()
    manifest_path = Path(manifest_path)
    root = Path(root).resolve()
    try:
        raw = manifest_path.read_bytes()
        manifest = json.loads(raw.decode("utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        report.fail("V000", f"cannot read manifest: {error}")
        return report
    manifest_sha = hashlib.sha256(raw).hexdigest()
    if not isinstance(manifest, dict):
        report.fail("V001", "manifest must be an object")
        return report
    scan_for_secrets(manifest, report)
    scan_self_references(manifest, manifest_sha, report)
    if manifest.get("schemaVersion") != SCHEMA_VERSION:
        report.fail("V001", "unsupported schemaVersion")
    for violation in schema_violations(manifest):
        report.fail("V002", violation)
    if report.violations:
        return report
    check_structure(manifest, report)
    if report.violations:
        return report
    check_fingerprint(root, manifest, manifest_path, report)
    check_files(root, manifest, report)
    check_locks(root, manifest, manifest_sha, report)
    check_status_honesty(manifest, report)
    check_evidence(manifest, mode, Path(evidence_root) if evidence_root else None, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate a release manifest (fail-closed).")
    parser.add_argument("manifest")
    parser.add_argument("--root", default=".")
    parser.add_argument("--mode", default="record", choices=["record", "ci", "release"])
    parser.add_argument("--evidence-root", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = validate(args.manifest, args.root, args.mode, args.evidence_root)
    if args.json:
        print(json.dumps({"ok": report.ok, "violations": report.violations},
                         indent=2, sort_keys=True, ensure_ascii=False))
    else:
        report.dump()
    if report.ok:
        print(f"PASS: release manifest satisfies leafreef.release-manifest/1 in {args.mode} mode")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
