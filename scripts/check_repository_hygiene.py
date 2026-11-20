#!/usr/bin/env python3
"""Read-only source hygiene checks: duplicate declarations, routes and CI/merge hazards."""
from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
HTTP_METHODS = frozenset(("get", "post", "put", "patch", "delete", "options", "head"))
JS_FUNCTION = re.compile(r"^\s*(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(", re.M)
HTML_ID = re.compile(r"\bid\s*=\s*[\"']([^\"']+)[\"']")
DANGEROUS_MERGE = re.compile(r"\b(?:git\s+(?:merge|push|rebase|reset|cherry-pick)|gh\s+pr\s+merge)\b")


def duplicates(pairs, label):
    seen = defaultdict(list)
    for key, line in pairs:
        seen[key].append(line)
    return [f"{label}: duplicate {key!r} at lines {', '.join(map(str, lines))}"
            for key, lines in sorted(seen.items()) if len(lines) > 1]


def python_issues(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    results = []
    def check_scope(nodes, scope):
        declarations = [(node.name, node.lineno) for node in nodes
                        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        results.extend(duplicates(declarations, f"{path}:{scope}"))
        for node in nodes:
            if isinstance(node, ast.ClassDef):
                check_scope(node.body, scope + "." + node.name)
    check_scope(tree.body, "module")
    if path.as_posix().endswith("/app/main.py"):
        routes = []
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                    continue
                attr = decorator.func
                if not isinstance(attr.value, ast.Name) or attr.value.id != "app" or attr.attr not in HTTP_METHODS:
                    continue
                if decorator.args and isinstance(decorator.args[0], ast.Constant) and isinstance(decorator.args[0].value, str):
                    routes.append(((attr.attr.upper(), decorator.args[0].value), node.lineno))
        results.extend(duplicates(routes, f"{path}:FastAPI"))
    return results


def javascript_issues(path):
    content = path.read_text(encoding="utf-8")
    return duplicates([(match.group(1), content.count("\n", 0, match.start()) + 1)
                       for match in JS_FUNCTION.finditer(content)], str(path))


def html_issues(path):
    content = path.read_text(encoding="utf-8")
    return duplicates([(match.group(1), content.count("\n", 0, match.start()) + 1)
                       for match in HTML_ID.finditer(content)], str(path))


def shell_issues(path):
    results = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if DANGEROUS_MERGE.search(line.split("#", 1)[0]):
            results.append(f"{path}:{n}: executable Git merge/push/rewriting command requires an owner-reviewed workflow")
    return results


def workflow_issues(path):
    text = path.read_text(encoding="utf-8")
    results = []
    events = re.search(r"(?m)^on:\s*\n(?P<body>(?:(?:  |\s{4,})[^\n]*\n)+)", text)
    # Both workflows run on PRs, while pushes on open PR branches must not
    # independently repeat costly qualification. Push on main remains checked.
    if not re.search(r"(?m)^on:\s*\n  push:\s*\n    branches:\s*\[main\]\s*\n  pull_request:\s*$", text):
        results.append(f"{path}: CI must run on pull_request plus push(main) only")
    if "permissions:\n  contents: read\n" not in text:
        results.append(f"{path}: workflow must retain read-only contents permission")
    if re.search(r"(?m)^\s+(?:contents|pull-requests|actions|id-token):\s*write\s*$", text):
        results.append(f"{path}: write permissions prohibited without an explicit governance review")
    if DANGEROUS_MERGE.search(text):
        results.append(f"{path}: workflow may not merge/push production automatically")
    return results


def scan(root=ROOT):
    issues = []
    for folder in ("app", "scripts"):
        for path in sorted((root / folder).glob("*.py")):
            issues.extend(python_issues(path))
    for path in sorted((root / "app" / "static").glob("*.js")):
        issues.extend(javascript_issues(path))
    for path in sorted((root / "app" / "static").glob("*.html")):
        issues.extend(html_issues(path))
    for path in sorted((root / "scripts").glob("*.sh")):
        issues.extend(shell_issues(path))
    for path in sorted((root / ".github" / "workflows").glob("*.yml")):
        issues.extend(workflow_issues(path))
    current, legacy = root / "README_AR.md", root / "README_AR_V5.md"
    if current.exists() and legacy.exists() and current.read_bytes() == legacy.read_bytes():
        issues.append("README_AR.md and README_AR_V5.md duplicate an entire document")
    return issues


def main():
    failures = scan()
    for failure in failures:
        print("FAIL:", failure)
    if failures:
        return 1
    print("PASS: unique module/class declarations, FastAPI routes, JS functions, HTML IDs;")
    print("PASS: no unsafe Git merge commands in tracked shell scripts or workflows;")
    print("PASS: read-only CI, PR-only checks and main-only push checks; no duplicate Arabic README.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
