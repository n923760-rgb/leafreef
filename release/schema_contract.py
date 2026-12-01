"""Single structural contract for release generation and validation (tooling only)."""
import json
import re
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name('release-manifest.schema.json')


def schema_violations(manifest):
    # Fail closed if tooling is unavailable. Do not print invalid values: they
    # could contain a secret. JSON Schema is shipped alongside this module.
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        return ['jsonschema release tooling is required']
    schema = json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))
    Draft202012Validator.check_schema(schema)
    issues = [f'JSON Schema rule {err.validator} failed at depth {len(err.absolute_path)}'
              for err in Draft202012Validator(schema).iter_errors(manifest)]
    # Python regex $ can accept a final newline. Enforce canonical identity
    # bytes using fullmatch in addition to the schema's portable pattern.
    if not issues:
        for field in ('commit', 'tree'):
            if not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64}|unknown)', manifest['source'][field]):
                issues.append('noncanonical Git identity')
    return issues
