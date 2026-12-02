#!/usr/bin/env python3
"""Run qualification commands and record their real outcome as JUnit XML.

Usage::

    python release/ci/run_and_record.py --suite browser --xml browser-results.xml \
        --case 'chromium-catalog::python scripts/check_catalog_browser.py'

Every case is executed; the XML records the true exit status and a sanitized tail
of the output. Nothing is synthesised: a case that did not run is not reported as
passed. Exit status is non-zero when any case fails.
"""
from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from redaction import redact  # noqa: E402

MAX_OUTPUT_CHARS = 8000
ABSOLUTE_PATH = re.compile(r"(?<![\w./-])/(?:[A-Za-z0-9._-]+/){1,}[A-Za-z0-9._-]*")


def sanitize(output: str, root: Path) -> str:
    text = output.replace(str(root), "<repo>")
    text = text.replace(str(Path.home()), "~")
    text = redact(text)
    return ABSOLUTE_PATH.sub("<path>", text)


def parse_case(raw: str):
    if "::" not in raw:
        raise SystemExit(f"--case must be 'label::command', got {raw!r}")
    label, command = raw.split("::", 1)
    label, command = label.strip(), command.strip()
    if not label or not command:
        raise SystemExit(f"--case needs a label and a command: {raw!r}")
    return label, command


def run_case(label, command, root, timeout):
    started = time.monotonic()
    try:
        completed = subprocess.run(
            ["bash", "-lc", command],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=os.environ.copy(),
        )
        output = (completed.stdout or "") + (completed.stderr or "")
        code = completed.returncode
    except subprocess.TimeoutExpired as expired:
        output = f"timed out after {timeout}s\n{expired.stdout or ''}{expired.stderr or ''}"
        code = 124
    duration = time.monotonic() - started
    return label, code, sanitize(output, root), duration


def write_junit(path: Path, suite: str, results):
    failures = sum(1 for _, code, _, _ in results if code != 0)
    root = ET.Element(
        "testsuite",
        {
            "name": suite,
            "tests": str(len(results)),
            "failures": str(failures),
            "errors": "0",
            "skipped": "0",
            "time": f"{sum(item[3] for item in results):.3f}",
        },
    )
    for label, code, output, duration in results:
        case = ET.SubElement(
            root,
            "testcase",
            {"classname": f"leafreef.ci.{suite}", "name": label, "time": f"{duration:.3f}"},
        )
        if code != 0:
            failure = ET.SubElement(
                case, "failure", {"message": f"command exited with status {code}"}
            )
            failure.text = output[-MAX_OUTPUT_CHARS:]
        else:
            stdout = ET.SubElement(case, "system-out")
            stdout.text = output[-MAX_OUTPUT_CHARS:]
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    return failures


def main(argv=None):
    parser = argparse.ArgumentParser(description="Record real command outcomes as JUnit XML.")
    parser.add_argument("--suite", required=True)
    parser.add_argument("--xml", required=True)
    parser.add_argument("--case", action="append", required=True,
                        help="'label::command' (repeatable)")
    parser.add_argument("--root", default=".")
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--fail-fast", action="store_true")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    cases = [parse_case(raw) for raw in args.case]
    results = []
    for label, command in cases:
        result = run_case(label, command, root, args.timeout)
        results.append(result)
        print(f"{'PASS' if result[1] == 0 else 'FAIL'} {label} (exit {result[1]})")
        if result[1] != 0:
            # Emit only the already sanitized diagnostic tail, not raw subprocess output.
            for line in result[2][-MAX_OUTPUT_CHARS:].splitlines():
                print("  | " + line)
        if args.fail_fast and result[1] != 0:
            break
    failures = write_junit(Path(args.xml), args.suite, results)
    print(f"wrote {args.xml}: {len(results)} cases, {failures} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
