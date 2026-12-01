#!/usr/bin/env python3
"""Run the standard-library test suite and emit per-test JUnit XML.

JUnit is written by ``unittest``'s own result object, so every recorded case is a
test that actually ran. Failures and errors keep their sanitized message.
"""
from __future__ import annotations

import argparse
import sys
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from redaction import redact  # noqa: E402


class RecordingResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records = []
        self._started = {}

    def startTest(self, test):
        self._started[test.id()] = time.monotonic()
        super().startTest(test)

    def _record(self, test, status, message=""):
        started = self._started.get(test.id(), time.monotonic())
        self.records.append(
            {"id": test.id(), "status": status,
             "message": redact(message or "")[:4000],
             "duration": time.monotonic() - started}
        )

    def addSuccess(self, test):
        super().addSuccess(test)
        self._record(test, "pass")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._record(test, "failure", self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err)
        self._record(test, "error", self._exc_info_to_string(err, test))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._record(test, "skipped", reason)


def write_junit(path: Path, suite: str, records) -> int:
    failures = sum(1 for item in records if item["status"] in {"failure", "error"})
    root = ET.Element(
        "testsuite",
        {
            "name": suite,
            "tests": str(len(records)),
            "failures": str(sum(1 for item in records if item["status"] == "failure")),
            "errors": str(sum(1 for item in records if item["status"] == "error")),
            "skipped": str(sum(1 for item in records if item["status"] == "skipped")),
            "time": f"{sum(item['duration'] for item in records):.3f}",
        },
    )
    for item in records:
        module = item["id"].rsplit(".", 1)[0]
        case = ET.SubElement(
            root,
            "testcase",
            {"classname": f"leafreef.{suite}.{module}", "name": item["id"],
             "time": f"{item['duration']:.3f}"},
        )
        if item["status"] in {"failure", "error"}:
            node = ET.SubElement(case, item["status"], {"message": item["message"].splitlines()[0][:512]})
            node.text = item["message"]
        elif item["status"] == "skipped":
            ET.SubElement(case, "skipped", {"message": item["message"][:512]})
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    return failures


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run unittest discovery and write JUnit.")
    parser.add_argument("--suite", default="identity")
    parser.add_argument("--start-dir", default="release/tests")
    parser.add_argument("--pattern", default="test_*.py")
    parser.add_argument("--xml", required=True)
    parser.add_argument("--allow-skips", action="store_true")
    args = parser.parse_args(argv)
    suite = unittest.defaultTestLoader.discover(args.start_dir, pattern=args.pattern, top_level_dir=args.start_dir)
    if suite.countTestCases() == 0:
        print("FAIL: no tests discovered", file=sys.stderr)
        return 1
    runner = unittest.TextTestRunner(verbosity=1, resultclass=RecordingResult, stream=sys.stderr)
    result = runner.run(suite)
    failures = write_junit(Path(args.xml), args.suite, result.records)
    skipped = sum(1 for item in result.records if item["status"] == "skipped")
    print(f"wrote {args.xml}: {len(result.records)} cases, {failures} failures, {skipped} skipped")
    if failures:
        return 1
    if skipped and not args.allow_skips:
        print("FAIL: skipped cases are not acceptable identity evidence", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
