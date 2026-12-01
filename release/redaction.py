#!/usr/bin/env python3
"""Shared redaction rules for release evidence.

Used by the manifest validator (reject a manifest carrying secrets or customer
data) and by the JUnit sanitizer (strip such values from logs before upload).
"""
from __future__ import annotations

import re

# Each entry: (compiled pattern, human label). Patterns must not match sha256
# digests, commit shas, file paths or Arabic prose, so evidence stays readable.
SECRET_PATTERNS = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"), "private key block"),
    (re.compile(r"(?i)\b(?:https?|postgres(?:ql)?|redis|amqp|mysql)://[^\s/@]+:[^\s/@]+@[^\s]+"), "credential URL"),
    (re.compile(r"(?i)\b(?:authorization\s*[:=]\s*)?(?:Bearer|Basic)\s+[A-Za-z0-9._+/=-]+"), "authorization value"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "JWT"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "AWS access key id"),
    (re.compile(r"\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}\b"), "GitHub token"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"), "API token"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "email address"),
    (re.compile(r"(?<!\d)(?:\+[1-9]\d{8,14}|(?:00966|966|0)5\d{8})(?!\d)"), "phone number"),
    (re.compile(r"(?i)(?<![a-z0-9])(?:[a-z0-9_-]*?(?:password|passwd|secret|token|api[_-]?key|authorization|cookie|credential)[a-z0-9_-]*)[\"']?\s*[=:]\s*(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"), "credential assignment"),
)

# Field names that must never appear in a release manifest.
FORBIDDEN_FIELD_NAMES = frozenset(
    {
        "password", "passwd", "secret", "client_secret", "private_key", "token",
        "access_token", "refresh_token", "api_key", "apikey", "authorization",
        "cookie", "cookies", "session", "sessionid", "credentials", "email",
        "phone", "phone_number", "customer", "customer_name", "customer_email",
        "customer_phone", "shipping_address", "address", "card_number", "cvv",
    }
)


def redact(text, replacement="<redacted>"):
    """Return ``text`` with secret-looking values replaced."""
    if not text:
        return text
    result = text
    for pattern, _label in SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result
