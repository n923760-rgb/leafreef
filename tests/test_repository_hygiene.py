"""Regression tests for the repository hygiene scanner; no GitHub/network access."""
from pathlib import Path
import textwrap

from scripts import check_repository_hygiene as h


def test_detects_same_scope_duplicate_python_declarations(tmp_path):
    src = tmp_path / "sample.py"
    src.write_text("def one(): pass\ndef one(): pass\n", encoding="utf-8")
    assert any("duplicate 'one'" in x for x in h.python_issues(src))


def test_allows_same_method_name_on_unrelated_classes_and_finds_class_duplicates(tmp_path):
    src = tmp_path / "sample.py"
    src.write_text(
        "class A:\n    def check(self): return 1\n"
        "class B:\n    def check(self): return 2\n",
        encoding="utf-8",
    )
    assert h.python_issues(src) == []
    src.write_text("class A:\n    def check(self): pass\n    def check(self): pass\n", encoding="utf-8")
    assert any("duplicate 'check'" in x for x in h.python_issues(src))


def test_detects_route_duplicates_by_method_and_path_but_allows_distinct_methods(tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    source = root / "main.py"
    source.write_text(
        "@app.get('/item')\ndef read(): pass\n"
        "@app.post('/item')\ndef create(): pass\n"
        "@app.get('/item')\ndef read_again(): pass\n",
        encoding="utf-8",
    )
    issues = h.python_issues(source)
    assert any("('GET', '/item')" in x for x in issues)
    assert not any("('POST', '/item')" in x for x in issues)


def test_detects_js_function_and_html_id_duplicates(tmp_path):
    js = tmp_path / "store.js"
    js.write_text("function price(){}\nfunction price(){}\n", encoding="utf-8")
    assert any("duplicate 'price'" in x for x in h.javascript_issues(js))
    html = tmp_path / "store.html"
    html.write_text('<div id="product"></div><div id="product"></div>', encoding="utf-8")
    assert any("duplicate 'product'" in x for x in h.html_issues(html))


def test_blocks_unguarded_merge_commands_in_shell_script(tmp_path):
    file = tmp_path / "deploy.sh"
    file.write_text("# git push main is an example, not executed\n"
                    "echo 'checking'\ngit merge --ff-only main\n", encoding="utf-8")
    assert len(h.shell_issues(file)) == 1


def test_ci_never_runs_duplicate_push_and_pr_qualifications(tmp_path):
    workflow = tmp_path / "ci.yml"
    header = "name: Test\non:\n  push:\n    branches: [main]\n  pull_request:\npermissions:\n  contents: read\n"
    workflow.write_text(header, encoding="utf-8")
    assert h.workflow_issues(workflow) == []
    workflow.write_text(header.replace("    branches: [main]\n", ""), encoding="utf-8")
    assert any("push(main)" in x for x in h.workflow_issues(workflow))
    workflow.write_text(header.replace("contents: read", "contents: write"), encoding="utf-8")
    assert any("permission" in x for x in h.workflow_issues(workflow))


def test_current_repository_hygiene_passes():
    assert h.scan() == []
