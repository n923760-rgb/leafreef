import json
import tempfile
import shutil
import unittest
from pathlib import Path
import support
from runtime_lock import expected_packages, check_packages
from generate_release_manifest import ManifestError


class RuntimeLockCandidateTests(unittest.TestCase):
    def test_pins_match_21_wheels(self):
        self.assertEqual(len(expected_packages(support.REPO_ROOT)), 21)

    def test_exact_packages_and_mismatch(self):
        root = support.REPO_ROOT
        rows = [{"name": n, "version": v} for n, v in expected_packages(root).items()]
        check_packages(root, rows + [{"name": "pip", "version": "25.0.1"}])
        with self.assertRaises(ValueError):
            check_packages(root, rows[:-1])
        with self.assertRaises(ValueError):
            check_packages(root, rows + [rows[0]])
        with self.assertRaises(ValueError):
            check_packages(root, rows + [{"name": "pytest", "version": "1.0"}])

    def test_tampered_lock_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(support.REPO_ROOT / "release/locks", root / "release/locks")
            path = root / "release/locks/runtime-postgres-linux-amd64.txt"
            path.write_text(path.read_text() + "\n")
            with self.assertRaises(ValueError):
                expected_packages(root)

    def test_pinned_base_and_conflicting_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = support.make_fixture(Path(tmp))
            shutil.copyfile(support.REPO_ROOT / "Dockerfile.postgres-preview", root / "Dockerfile.postgres-preview")
            manifest = support.manifest_for(root, dockerfile_path="Dockerfile.postgres-preview")
            self.assertEqual(manifest["build"]["baseImage"]["digest"], manifest["build"]["baseImage"]["reference"].rsplit("@", 1)[1])
            with self.assertRaises(ManifestError):
                support.manifest_for(root, dockerfile_path="Dockerfile.postgres-preview", base_image_digest="sha256:" + "0" * 64)
