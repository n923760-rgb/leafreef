#!/usr/bin/env python3
"""Sanitize JUnit XML before it is uploaded as release evidence.

Removes: the machine's absolute paths, environment-derived ``properties`` blocks,
and any value matching the shared redaction rules. Test names, case counts and
pass/fail outcomes are preserved byte-for-byte in meaning, so the artifact stays
auditable.
"""
from __future__ import annotations

import argparse
import re
import os
import tempfile
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from redaction import redact  # noqa: E402


def sanitize_text(text, root):
    if not text:
        return text
    value = text.replace(str(root), "<repo>").replace(str(Path.home()), "~")
    value = re.sub(r"(?<![\w./-])/(?:[A-Za-z0-9._-]+/){1,}[A-Za-z0-9._-]*", "<path>", value)
    return redact(value)


# Free-form stdout, stderr, traceback bodies, property values and unknown
# elements are not suitable for upload: no regex can detect arbitrary secrets.
# Keep result topology and only the metadata needed to count and identify tests.
ALLOWED = {
    "testsuites": {"name", "tests", "failures", "errors", "skipped", "time"},
    "testsuite": {"name", "tests", "failures", "errors", "skipped", "time"},
    "testcase": {"name", "classname", "file", "line", "time"},
    "failure": set(), "error": set(), "skipped": set(),
    "system-out": set(), "system-err": set(),
}


def sanitize_tree(tree, root):
    before = [(c.find("failure") is not None, c.find("error") is not None, c.find("skipped") is not None)
              for c in tree.iter("testcase")]

    def clean(element):
        if element.tag not in ALLOWED:
            raise ValueError("unsupported JUnit root/element")
        for key in list(element.attrib):
            if key not in ALLOWED[element.tag]:
                del element.attrib[key]
            else:
                value = element.get(key)
                if key in {"tests", "failures", "errors", "skipped", "line", "time"} and not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
                    del element.attrib[key]
                else:
                    element.set(key, sanitize_text(value, root))
        element.text = None
        element.tail = None
        if element.tag in {"failure", "error", "skipped"}:
            element.set("message", {"failure": "test failed", "error": "test error", "skipped": "test skipped"}[element.tag])
        if element.tag in {"failure", "error", "skipped", "system-out", "system-err"}:
            for child in list(element):
                element.remove(child)
            return
        permitted = {"testsuites": {"testsuite", "testcase"}, "testsuite": {"testsuite", "testcase"},
                     "testcase": {"failure", "error", "skipped"}}[element.tag]
        for child in list(element):
            if child.tag not in permitted:
                element.remove(child)
            else:
                clean(child)
    clean(tree.getroot())
    after = [(c.find("failure") is not None, c.find("error") is not None, c.find("skipped") is not None)
             for c in tree.iter("testcase")]
    if before != after:
        raise ValueError("sanitization changed JUnit case count or outcome")
    return tree


def sanitize_file(path: Path, root: Path, out_dir=None) -> Path:
    tree = ET.parse(path)
    sanitize_tree(tree, root)
    target = path if out_dir is None else Path(out_dir) / path.name
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=target.parent, prefix=".sanitized-")
    try:
        with os.fdopen(fd, "wb") as stream:
            tree.write(stream, encoding="utf-8", xml_declaration=True)
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description="Sanitize JUnit XML evidence.")
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--root", default=".")
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    for raw in args.paths:
        path = Path(raw)
        if not path.is_file():
            print(f"FAIL: missing JUnit file {path}", file=sys.stderr)
            return 1
        target = sanitize_file(path, root, args.out_dir)
        print(f"sanitized {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
