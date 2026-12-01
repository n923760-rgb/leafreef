"""Check pinned candidate dependency closure without claiming release readiness."""
import hashlib
import json
import re


def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def expected_packages(root):
    path = root / "release/locks/runtime-postgres-linux-amd64.txt"
    if not path.exists():
        return None  # older synthetic fixtures only; actual Dockerfile COPY requires it
    raw = path.read_bytes()
    meta = json.loads((root / "release/locks/runtime-lock.json").read_text())
    if hashlib.sha256(raw).hexdigest() != meta["candidateLock"]["sha256"]:
        raise ValueError("runtime lock digest mismatch")
    expected = {}
    for line in raw.decode().splitlines():
        match = re.fullmatch(r"([a-z0-9-]+)==([A-Za-z0-9_.+!-]+) --hash=sha256:([0-9a-f]{64})", line)
        if match is None or match[1] in expected:
            raise ValueError("invalid or duplicate runtime pin")
        expected[match[1]] = (match[2], "sha256:" + match[3])
    entries = meta["dependencies"]
    declared = {row["name"]: (row["resolved"], row["hashes"][0]) for row in entries}
    if not expected or len(entries) != len(declared) or expected != declared:
        raise ValueError("runtime lock inventory mismatch")
    return {name: value[0] for name, value in expected.items()}


def check_packages(root, packages):
    expected = expected_packages(root)
    if expected is None:
        return
    actual = {}
    for row in packages:
        name = canonical(row["name"])
        if name == "pip":
            continue  # base-image bootstrap tool, pinned by base digest
        if name in actual:
            raise ValueError("duplicate installed distribution")
        actual[name] = row["version"]
    if actual != expected:
        raise ValueError("image dependency inventory differs from runtime lock")
