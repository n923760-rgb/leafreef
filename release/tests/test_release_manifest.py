"""Deterministic identity, manifest, lock and validation tests (stdlib only)."""
from __future__ import annotations

import json
import re
import os
import tempfile
import unittest
from pathlib import Path

import support
from generate_release_manifest import ManifestError, build_manifest, dump_manifest
from redaction import redact
from source_fingerprint import FingerprintError, compute_fingerprint
from validate_release_manifest import validate


class FingerprintTests(unittest.TestCase):
    def test_stable_across_creation_order(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            for target in (Path(first), Path(second)):
                (target / "b").mkdir()
                (target / "b" / "two.txt").write_text("two\n", encoding="utf-8")
                (target / "a.txt").write_text("one\n", encoding="utf-8")
            self.assertEqual(compute_fingerprint(first)["fingerprint"],
                             compute_fingerprint(second)["fingerprint"])

    def test_content_change_changes_fingerprint(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "file.txt"
            path.write_text("one\n", encoding="utf-8")
            before = compute_fingerprint(root)["fingerprint"]
            path.write_text("two\n", encoding="utf-8")
            self.assertNotEqual(before, compute_fingerprint(root)["fingerprint"])

    def test_evidence_prefix_is_excluded(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "file.txt").write_text("x\n", encoding="utf-8")
            before = compute_fingerprint(root)
            evidence = Path(root) / "release" / "evidence"
            evidence.mkdir(parents=True)
            (evidence / "manifest.json").write_text("{}\n", encoding="utf-8")
            after = compute_fingerprint(root)
            self.assertEqual(before["fingerprint"], after["fingerprint"])
            self.assertIn("release/evidence/", after["excludes"])

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "real.txt"
            target.write_text("x\n", encoding="utf-8")
            os.symlink(target, Path(root) / "link.txt")
            with self.assertRaises(FingerprintError):
                compute_fingerprint(root)


class ManifestGeneratorTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = support.make_fixture(Path(self._tmp.name) / "repo")

    def tearDown(self):
        self._tmp.cleanup()

    def test_byte_identical_output_for_identical_inputs(self):
        first = dump_manifest(self.manifest())
        second = dump_manifest(self.manifest())
        self.assertEqual(first, second)

    def test_requires_explicit_timestamp(self):
        previous = os.environ.pop("SOURCE_DATE_EPOCH", None)
        try:
            with self.assertRaises(ManifestError):
                build_manifest(
                    self.root, version="7.1.0", tag=None, channel="candidate",
                    commit="unknown", tree="unknown", commit_source="unknown",
                    platform="linux/amd64", image_tag="leafreef-app:ci",
                    local_image_id=None, registry_digest=None, base_image_digest=None,
                )
        finally:
            if previous is not None:
                os.environ["SOURCE_DATE_EPOCH"] = previous

    def test_unavailable_identity_is_null_with_blockers(self):
        manifest = self.manifest()
        self.assertIsNone(manifest["build"]["localImageId"])
        self.assertIsNone(manifest["build"]["registryDigest"])
        self.assertIsNone(manifest["build"]["baseImage"]["digest"])
        self.assertEqual(manifest["build"]["baseImage"]["identityStatus"], "unpinned")
        self.assertEqual(manifest["status"]["identity"], "incomplete")
        self.assertEqual(manifest["status"]["reproducibility"], "not-claimed")
        categories = {item["category"] for item in manifest["blockers"]}
        self.assertIn("base-image-identity", categories)
        self.assertIn("registry-digest", categories)

    def test_never_claims_reproducibility_with_pinned_digests_only(self):
        manifest = self.manifest(
            base_image_digest="sha256:" + "a" * 64,
            local_image_id="sha256:" + "b" * 64,
        )
        self.assertEqual(manifest["status"]["identity"], "incomplete")
        self.assertEqual(manifest["status"]["reproducibility"], "not-claimed")

    def test_refuses_premature_complete_lock(self):
        path = self.root / "release" / "locks" / "runtime-lock.json"
        lock = support.read_json(path)
        lock["complete"] = True
        support.write_json(path, lock)
        with self.assertRaises(ManifestError):
            self.manifest()

    def test_partial_evidence_is_declared_not_hidden(self):
        manifest = self.manifest()
        self.assertEqual(manifest["evidence"]["completeness"], "partial")
        self.assertEqual(len(manifest["evidence"]["unverifiedSuites"]), 10)
        self.assertEqual(manifest["evidence"]["suites"], [])

    def test_complete_evidence_when_all_required_suites_present(self):
        junit_dir = Path(self._tmp.name) / "junit"
        for name, total in (("python-results.xml", 480), ("node-results.xml", 175),
                            ("native-results.xml", 73), ("container-results.xml", 1),
                            ("backup-results.xml", 1), ("browser-results.xml", 4),
                            ("identity-results.xml", 3), ("notification-results.xml", 15),
                            ("ops-results.xml", 13), ("notification-browser-results.xml", 1)):
            support.junit(junit_dir / name, name.split("-")[0], total)
        manifest = self.manifest(junit_dirs=(junit_dir,))
        self.assertEqual(manifest["evidence"]["completeness"], "complete")
        self.assertEqual(manifest["evidence"]["unverifiedSuites"], [])
        self.assertEqual(len(manifest["evidence"]["suites"]), 10)

    def test_unknown_junit_file_is_rejected(self):
        junit_dir = Path(self._tmp.name) / "junit"
        support.junit(junit_dir / "mystery.xml", "mystery", 1)
        with self.assertRaises(ManifestError):
            self.manifest(junit_dirs=(junit_dir,))

    def test_duplicate_junit_suite_is_rejected(self):
        first = Path(self._tmp.name) / "one"
        second = Path(self._tmp.name) / "two"
        support.junit(first / "identity-results.xml", "identity", 1)
        support.junit(second / "identity-results.xml", "identity", 1)
        with self.assertRaises(ManifestError):
            self.manifest(junit_dirs=(first, second))

    def test_fingerprint_excludes_evidence_output(self):
        manifest = self.manifest()
        self.assertEqual(manifest["source"]["fingerprintAlgorithm"], "leafreef-source-sha256/1")
        self.assertIn("release/evidence/", manifest["source"]["excludes"])
        support.write_manifest(self.root, manifest)
        self.assertEqual(
            support.fingerprint(self.root)["fingerprint"],
            manifest["source"]["fingerprint"],
        )

    def manifest(self, **overrides):
        return support.manifest_for(self.root, **overrides)


class ManifestValidatorTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = support.make_fixture(Path(self._tmp.name) / "repo")
        self.manifest = support.manifest_for(self.root)
        self.path = support.write_manifest(self.root, self.manifest)

    def tearDown(self):
        self._tmp.cleanup()

    def rewrite(self, manifest):
        self.path.write_text(dump_manifest(manifest), encoding="utf-8")
        return validate(self.path, self.root, "record")

    def codes(self, report):
        return {violation["code"] for violation in report.violations}

    def test_honest_incomplete_manifest_passes(self):
        report = validate(self.path, self.root, "record")
        self.assertTrue(report.ok, report.violations)

    def test_fingerprint_mismatch_rejected(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["source"]["fingerprint"] = "0" * 64
        report = self.rewrite(manifest)
        self.assertIn("V010", self.codes(report))

    def test_manifest_inside_tree_without_exclusion_rejected(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["source"]["excludes"] = ["notes/"]
        report = self.rewrite(manifest)
        self.assertIn("V022", self.codes(report))

    def test_self_hash_rejected(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["manifestSha256"] = self.manifest["source"]["fingerprint"]
        report = self.rewrite(manifest)
        self.assertIn("V020", self.codes(report))

    def test_secret_field_rejected(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["notes"] = ["token=abcdef"]
        report = self.rewrite(manifest)
        self.assertIn("V031", self.codes(report))

    def test_customer_email_rejected(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["notes"] = ["owner: someone@example.com"]
        report = self.rewrite(manifest)
        self.assertIn("V031", self.codes(report))

    def test_circular_lock_rejected(self):
        manifest_path = self.path
        import hashlib
        manifest_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        lock_path = self.root / "release" / "locks" / "runtime-lock.json"
        lock = support.read_json(lock_path)
        lock["manifestSha256"] = manifest_sha
        support.write_json(lock_path, lock)
        manifest = json.loads(json.dumps(self.manifest))
        manifest["dependencies"]["runtime"]["sha256"] = hashlib.sha256(lock_path.read_bytes()).hexdigest()
        report = self.rewrite(manifest)
        self.assertIn("V021", self.codes(report))

    def test_dishonest_complete_identity_rejected(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["status"]["identity"] = "complete"
        report = self.rewrite(manifest)
        self.assertIn("V060", self.codes(report))

    def test_reproducibility_claim_requires_identity(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["status"]["reproducibility"] = "claimed"
        report = self.rewrite(manifest)
        self.assertIn("V061", self.codes(report))

    def test_missing_blocker_rejected(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["blockers"] = [item for item in manifest["blockers"]
                               if item["category"] != "base-image-identity"]
        report = self.rewrite(manifest)
        self.assertIn("V063", self.codes(report))

    def test_dockerfile_hash_mismatch_rejected(self):
        (self.root / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
        report = validate(self.path, self.root, "record")
        self.assertIn("V040", self.codes(report))

    def test_base_image_reference_must_match_dockerfile(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["build"]["baseImage"]["reference"] = "python:3.11-slim"
        report = self.rewrite(manifest)
        self.assertIn("V043", self.codes(report))

    def test_lock_hash_mismatch_rejected(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["dependencies"]["dev"]["sha256"] = "f" * 64
        report = self.rewrite(manifest)
        self.assertIn("V055", self.codes(report))

    def test_schema_version_enforced(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["schemaVersion"] = "leafreef.release-manifest/0"
        report = self.rewrite(manifest)
        self.assertIn("V001", self.codes(report))

    def test_ci_mode_requires_owned_suites(self):
        report = validate(self.path, self.root, "ci")
        self.assertIn("V076", self.codes(report))

    def test_release_mode_requires_complete_identity(self):
        report = validate(self.path, self.root, "release")
        self.assertIn("V077", self.codes(report))

    def test_native_case_gate_enforced(self):
        junit_dir = self.root / "release" / "evidence"
        support.junit(junit_dir / "native-results.xml", "native", 72)
        support.junit(junit_dir / "container-results.xml", "container", 1)
        support.junit(junit_dir / "backup-results.xml", "backup", 1)
        support.junit(junit_dir / "identity-results.xml", "identity", 1)
        manifest = support.manifest_for(self.root, junit_dirs=(junit_dir,))
        support.write_manifest(self.root, manifest)
        report = validate(self.path, self.root, "ci", evidence_root=junit_dir)
        self.assertIn("V072", self.codes(report))

    def test_python_environment_skips_are_allowed_but_visible(self):
        junit_dir = self.root / "release" / "evidence"
        support.junit(junit_dir / "python-results.xml", "python", 480, skipped=59)
        support.junit(junit_dir / "container-results.xml", "container", 1)
        support.junit(junit_dir / "backup-results.xml", "backup", 1)
        support.junit(junit_dir / "identity-results.xml", "identity", 56)
        manifest = support.manifest_for(self.root, junit_dirs=(junit_dir,))
        support.write_manifest(self.root, manifest)
        report = validate(self.path, self.root, "ci", evidence_root=junit_dir)
        self.assertNotIn("V073", self.codes(report))
        recorded = {item["suite"]: item for item in manifest["evidence"]["suites"]}["python"]
        self.assertEqual(recorded["skipped"], 59)

    def test_skipped_evidence_rejected(self):
        junit_dir = self.root / "release" / "evidence"
        support.junit(junit_dir / "native-results.xml", "native", 73, skipped=1)
        support.junit(junit_dir / "container-results.xml", "container", 1)
        support.junit(junit_dir / "backup-results.xml", "backup", 1)
        support.junit(junit_dir / "identity-results.xml", "identity", 1)
        manifest = support.manifest_for(self.root, junit_dirs=(junit_dir,))
        support.write_manifest(self.root, manifest)
        report = validate(self.path, self.root, "ci", evidence_root=junit_dir)
        self.assertIn("V073", self.codes(report))


class LockFormatTests(unittest.TestCase):
    def test_classes_have_distinct_formats_and_required_keys(self):
        from validate_release_manifest import LOCK_FORMATS, LOCK_REQUIRED_KEYS

        self.assertEqual(len(set(LOCK_FORMATS.values())), 3)
        self.assertNotEqual(LOCK_REQUIRED_KEYS["runtime"], LOCK_REQUIRED_KEYS["dev"])
        self.assertNotEqual(LOCK_REQUIRED_KEYS["dev"], LOCK_REQUIRED_KEYS["test"])
        self.assertNotEqual(LOCK_REQUIRED_KEYS["runtime"], LOCK_REQUIRED_KEYS["test"])

    def test_repository_locks_are_incomplete_and_unresolved(self):
        for name in ("runtime", "dev", "test"):
            lock = support.read_json(support.REPO_ROOT / "release" / "locks" / f"{name}-lock.json")
            self.assertIs(lock["complete"], False, name)
            self.assertTrue(lock.get("blockedReason"), name)
            self.assertTrue(lock.get("blockedEvidence"), name)
            entries = lock.get("dependencies", [])
            if name == "test" and lock.get("resolutionModel") != "shared-python-lock":
                entries = [pkg for suite in lock["suites"] for pkg in suite.get("packages", [])]
            for entry in entries:
                self.assertTrue(entry.get("hashes"), entry["name"])
                self.assertTrue(all(re.fullmatch(r"sha256:[0-9a-f]{64}", h) for h in entry["hashes"]))
                self.assertIn("declared", entry)
                if entry.get("resolved") is None:
                    continue
                self.assertRegex(entry["resolved"], r"^\d+\.\d+")

    def test_format_swap_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = support.make_fixture(Path(tmp) / "repo")
            runtime = root / "release" / "locks" / "runtime-lock.json"
            dev = support.read_json(root / "release" / "locks" / "dev-lock.json")
            support.write_json(runtime, dev)
            with self.assertRaises(ManifestError):
                support.manifest_for(root)


class RedactionTests(unittest.TestCase):
    def test_redacts_credentials_and_customer_data(self):
        text = "password=hunter2 contact +966512345678 user@example.com"
        cleaned = redact(text)
        self.assertNotIn("hunter2", cleaned)
        self.assertNotIn("user@example.com", cleaned)
        self.assertNotIn("+966512345678", cleaned)

    def test_keeps_hashes_and_paths_readable(self):
        text = "release/source_fingerprint.py 3a5dd24d7f7281aebe27e0c8bda4b9740e78e9930137fd6ace7d3bb7522364d4"
        self.assertEqual(redact(text), text)


if __name__ == "__main__":
    unittest.main()


class FingerprintRedactionTests(unittest.TestCase):
    def test_phone_like_digits_only_exempt_in_typed_source_fingerprint(self):
        from validate_release_manifest import Report, scan_for_secrets
        digest = 'a' * 54 + '0500000000'
        report = Report()
        scan_for_secrets({'source': {'fingerprint': digest}}, report)
        self.assertTrue(report.ok)
        report = Report()
        scan_for_secrets({'evidence': {'suites': [{'sha256': digest}]}}, report)
        self.assertTrue(report.ok)
        for manifest in (
            {'source': {'fingerprint': '0500000000'}},
            {'source': {'note': digest}},
            {'source': {'fingerprint': digest + ' not a hash'}},
        ):
            report = Report()
            scan_for_secrets(manifest, report)
            self.assertIn('V031', [v['code'] for v in report.violations])
