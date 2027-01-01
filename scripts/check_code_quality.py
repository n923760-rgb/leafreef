#!/usr/bin/env python3
"""Zero-dependency static quality gates for the Leaf Reef repository."""
import ast
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
errors = []

for path in sorted((ROOT / 'app').rglob('*.py')):
    source = path.read_text(encoding='utf-8')
    tree = ast.parse(source, filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            errors.append(f'{path.relative_to(ROOT)}:{node.lineno}: bare except')
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {'eval', 'exec'}:
            errors.append(f'{path.relative_to(ROOT)}:{node.lineno}: {node.func.id} call')

for path in sorted((ROOT / 'app' / 'static').glob('*.js')):
    source = path.read_text(encoding='utf-8')
    if re.search(r'\bdebugger\s*;', source):
        errors.append(f'{path.relative_to(ROOT)}: debugger statement')
    if 'console.log(' in source:
        errors.append(f'{path.relative_to(ROOT)}: console.log call')

for path in sorted((ROOT / 'app' / 'static').glob('*.html')):
    source = path.read_text(encoding='utf-8')
    for match in re.finditer(r'(?:src|href)="(/static/[^"]+\.(?:js|css))"', source):
        errors.append(f'{path.relative_to(ROOT)}: unversioned asset {match.group(1)}')

admin_css = ROOT / 'app' / 'static' / 'admin.css'
if admin_css.exists():
    admin_bytes = admin_css.stat().st_size
    admin_text = admin_css.read_text(encoding='utf-8')
    if admin_bytes > 120000 or 'body.adminPage' not in admin_text:
        errors.append(f'app/static/admin.css: bundle grew to {admin_bytes} bytes or lost admin rules')
    storefront_css = (ROOT / 'app' / 'static' / 'storefront.css').read_text(encoding='utf-8')
    if '</style>' in storefront_css or '<script' in storefront_css:
        errors.append('app/static/storefront.css: unexpected markup embedded')

if errors:
    print('\n'.join(errors))
    sys.exit(1)
print('code_quality_checks=PASS')
