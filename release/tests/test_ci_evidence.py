"""Evidence pipeline tests: JUnit generation from real commands, sanitization and CI invariants."""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import support

REPO = support.REPO_ROOT
CI_SCRIPT = support.RELEASE_DIR / "ci"
QUALIFICATION = REPO / ".github" / "workflows" / "qualification.yml"
NOTIFICATIONS = REPO / ".github" / "workflows" / "whatsapp-notifications.yml"


class RunAndRecordTests(unittest.TestCase):
    def run_recorder(self, *cases):
        with tempfile.TemporaryDirectory() as tmp:
            xml = Path(tmp) / "results.xml"
            command = [sys.executable, str(CI_SCRIPT / "run_and_record.py"),
                       "--suite", "browser", "--xml", str(xml), "--root", str(REPO)]
            for case in cases:
                command += ["--case", case]
            completed = subprocess.run(command, capture_output=True, text=True)
            self.assertTrue(xml.is_file(), completed.stderr)
            return completed, ET.parse(xml).getroot()

    def test_successful_case_is_recorded_as_one_passing_test(self):
        completed, suite = self.run_recorder("echo-ok::echo hello")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(suite.get("tests"), "1")
        self.assertEqual(suite.get("failures"), "0")
        self.assertEqual(suite.findall(".//testcase")[0].get("name"), "echo-ok")

    def test_failing_case_fails_the_step_and_is_recorded(self):
        completed, suite = self.run_recorder("failing::exit 3")
        self.assertEqual(completed.returncode, 1)
        self.assertEqual(suite.get("failures"), "1")
        failure = suite.findall(".//testcase")[0].find("failure")
        self.assertIn("status 3", failure.get("message"))

    def test_all_cases_run_even_after_a_failure(self):
        completed, suite = self.run_recorder("first::exit 1", "second::echo ok")
        self.assertEqual(len(suite.findall(".//testcase")), 2)
        self.assertEqual(completed.returncode, 1)

    def test_output_is_sanitized(self):
        completed, suite = self.run_recorder("leaky::echo 'owner someone@example.com'")
        self.assertEqual(completed.returncode, 0)
        output = suite.findall(".//testcase")[0].find("system-out").text
        self.assertNotIn("someone@example.com", output)
        self.assertIn("<redacted>", output)


class UnittestJunitTests(unittest.TestCase):
    def run_converter(self, body, *extra):
        with tempfile.TemporaryDirectory() as tmp:
            suite_dir = Path(tmp) / "suite"
            suite_dir.mkdir()
            (suite_dir / "test_sample.py").write_text(body, encoding="utf-8")
            xml = Path(tmp) / "identity-results.xml"
            completed = subprocess.run(
                [sys.executable, str(CI_SCRIPT / "unittest_junit.py"),
                 "--xml", str(xml), "--start-dir", str(suite_dir), *extra],
                capture_output=True, text=True,
            )
            self.assertTrue(xml.is_file(), completed.stderr)
            return completed, ET.parse(xml).getroot()

    def test_one_case_per_executed_test(self):
        body = (
            "import unittest\n"
            "class Sample(unittest.TestCase):\n"
            "    def test_one(self):\n        pass\n"
            "    def test_two(self):\n        pass\n"
        )
        completed, suite = self.run_converter(body)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(suite.get("tests"), "2")
        self.assertEqual(suite.get("failures"), "0")
        names = {case.get("name") for case in suite.findall(".//testcase")}
        self.assertEqual(names, {"test_sample.Sample.test_one", "test_sample.Sample.test_two"})

    def test_failure_is_recorded_and_fails(self):
        body = (
            "import unittest\n"
            "class Sample(unittest.TestCase):\n"
            "    def test_bad(self):\n        self.assertEqual(1, 2)\n"
        )
        completed, suite = self.run_converter(body)
        self.assertEqual(completed.returncode, 1)
        self.assertEqual(suite.get("failures"), "1")
        self.assertIn("AssertionError", suite.findall(".//failure")[0].text)

    def test_skipped_identity_case_is_rejected(self):
        body = (
            "import unittest\n"
            "class Sample(unittest.TestCase):\n"
            "    @unittest.skip('not here')\n    def test_skip(self):\n        pass\n"
        )
        completed, suite = self.run_converter(body)
        self.assertEqual(completed.returncode, 1)
        self.assertEqual(suite.get("skipped"), "1")


class SanitizerTests(unittest.TestCase):
    def test_removes_properties_absolute_paths_and_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            xml = Path(tmp) / "sample.xml"
            xml.write_text(
                '<?xml version="1.0"?>'
                '<testsuite name="python" tests="1"><properties><property name="env" value="TOKEN=x"/></properties>'
                f'<testcase classname="c" name="t"><failure message="boom">'
                f'{REPO}/app/main.py password=secret123</failure></testcase></testsuite>',
                encoding="utf-8",
            )
            completed = subprocess.run(
                [sys.executable, str(CI_SCRIPT / "sanitize_junit.py"), str(xml), "--root", str(REPO)],
                capture_output=True, text=True,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            text = xml.read_text(encoding="utf-8")
            self.assertNotIn("<properties>", text)
            self.assertNotIn("secret123", text)
            self.assertNotIn(str(REPO), text)
            root = ET.parse(xml).getroot()
            self.assertEqual(root.get("tests"), "1")
            self.assertEqual(len(root.findall(".//testcase")), 1)

    def test_missing_file_fails(self):
        completed = subprocess.run(
            [sys.executable, str(CI_SCRIPT / "sanitize_junit.py"), "/nonexistent/results.xml"],
            capture_output=True, text=True,
        )
        self.assertEqual(completed.returncode, 1)


class WorkflowInvariantTests(unittest.TestCase):
    def setUp(self):
        self.qualification = QUALIFICATION.read_text(encoding="utf-8")
        self.notifications = NOTIFICATIONS.read_text(encoding="utf-8")
        self.all_text = self.qualification + self.notifications

    def test_five_check_names_are_preserved(self):
        def job_names(text):
            jobs = text.split("\njobs:\n", 1)[1]
            return set(re.findall(r"(?m)^  ([a-z][a-z0-9-]+):$", jobs))

        names = job_names(self.qualification) | job_names(self.notifications)
        expected = {"regression", "native-postgres", "container-preview",
                    "browser-catalog", "notification-postgres-and-mobile"}
        self.assertEqual(names, expected)

    def test_read_only_permissions_and_no_publishing(self):
        for text in (self.qualification, self.notifications):
            self.assertIn("permissions:\n  contents: read\n", text)
            self.assertNotRegex(text, r"(?m)^\s+(contents|pull-requests|actions|id-token):\s*write")

    def test_production_image_is_built_exactly_once(self):
        builds = re.findall(r"docker build --file Dockerfile\.postgres-preview\s", self.qualification)
        self.assertEqual(len(builds), 1)
        self.assertIn("--iidfile release/evidence/image-id.txt", self.qualification)
        self.assertIn('--build-arg SOURCE_COMMIT="${GITHUB_SHA}"', self.qualification)

    def test_all_seven_junit_suites_are_produced(self):
        for filename in ("python-results.xml", "node-results.xml", "native-results.xml",
                         "container-results.xml", "backup-results.xml", "browser-results.xml",
                         "identity-results.xml"):
            self.assertIn(filename, self.all_text, filename)

    def test_junit_evidence_is_uploaded_and_sanitized(self):
        self.assertIn("sanitize_junit.py", self.qualification)
        self.assertEqual(
            len(re.findall(r"uses: actions/upload-artifact@", self.qualification)), 6
        )
        for artifact in ("evidence-python-node", "evidence-native-postgres",
                         "evidence-release-identity", "evidence-browser",
                         "product-detail-review"):
            self.assertIn(artifact, self.qualification)
        self.assertIn("evidence-notifications", self.notifications)

    def test_image_transport_is_separate_from_junit_and_main_push_only(self):
        job = self.qualification.split("  container-preview:\n", 1)[1].split("  browser-catalog:\n", 1)[0]
        export = job.index("- name: Export the tested PostgreSQL image")
        upload = job.index("- name: Retain exact image for owner-approved promotion")
        self.assertLess(job.index("- name: Generate and enforce the release manifest"), export)
        self.assertLess(export, upload)
        self.assertIn("python release/promotion.py export --root .", job[export:upload])
        self.assertIn("--image-report release/evidence/junit/image-check.json", job[export:upload])
        transport = job[upload:]
        self.assertIn("if: github.event_name == 'push' && github.ref == 'refs/heads/main'", transport)
        self.assertIn("name: qualified-postgres-image-${{ github.run_attempt }}", transport)
        self.assertIn("path: ${{ runner.temp }}/leafreef-qualified-image/", transport)
        self.assertIn("if-no-files-found: error", transport)
        self.assertNotIn("release/evidence/junit", transport)

    def test_seventy_eight_native_cases_gate_is_intact(self):
        self.assertIn("assert len(cases) == 78", self.qualification)
        self.assertIn("Expected all 78 native cases", self.qualification)
        from validate_release_manifest import SUITE_CASE_GATES
        self.assertEqual(SUITE_CASE_GATES["native-postgres"], 78)

    def test_skip_detection_is_intact(self):
        self.assertIn("c.find('skipped') is None", self.qualification)
        self.assertIn("assert len(cases)==15", self.notifications)
        self.assertIn("assert len(cases)==13", self.notifications)

    def test_manifest_modes_used_as_documented(self):
        self.assertIn("--mode ci --evidence-root release/evidence/junit", self.qualification)
        self.assertIn("--mode record", self.qualification)

    def test_actions_are_pinned_to_commit_shas(self):
        for match in re.findall(r"uses: ([^\s@]+)@([^\s]+)", self.all_text):
            self.assertRegex(match[1], r"^[0-9a-f]{40}$", match[0])

    def test_evidence_outputs_live_inside_the_excluded_prefix(self):
        self.assertNotRegex(self.qualification, r"--junitxml=(?!release/evidence/junit/)")
        self.assertNotRegex(self.notifications, r"--junitxml=(?!release/evidence/junit/)")


if __name__ == "__main__":
    unittest.main()
