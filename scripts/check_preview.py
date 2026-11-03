#!/usr/bin/env python3
"""Read-only preview wiring checks. Credentials come from environment, never argv."""
import argparse
import base64
import ipaddress
import json
import os
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from urllib.error import HTTPError, URLError


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validate_url(value):
    p = urlsplit(value)
    if p.scheme not in ('http', 'https') or not p.hostname or p.username or p.password or p.query or p.fragment or p.path not in ('', '/'):
        raise ValueError('Use an origin only, without credentials, path, query or fragment')
    try:
        p.port
    except ValueError as exc:
        raise ValueError('Invalid port') from exc
    try:
        local = p.hostname == 'localhost' or ipaddress.ip_address(p.hostname).is_loopback
    except ValueError:
        local = p.hostname == 'localhost'
    if p.scheme == 'http' and not local:
        raise ValueError('HTTPS is required outside loopback')
    return value.rstrip('/')


def check_preview(origin, username, password, transport=None):
    origin = validate_url(origin)
    if not username or not password:
        raise ValueError('ADMIN_USER and ADMIN_PASSWORD are required in the environment')
    token = base64.b64encode((username + ':' + password).encode()).decode()
    host = urlsplit(origin).hostname
    try:
        local = host == 'localhost' or ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = False
    opener = build_opener(NoRedirects(), *([ProxyHandler({})] if local else []))

    def fetch(path, authenticated=False):
        req = Request(origin + path, headers={'Accept': 'application/json', **({'Authorization': 'Basic ' + token} if authenticated else {})})
        try:
            with opener.open(req, timeout=10) as response:
                raw = response.read(2 * 1024 * 1024 + 1)
                if len(raw) > 2 * 1024 * 1024:
                    raise ValueError('Response exceeded check size limit')
                return response.status, json.loads(raw)
        except HTTPError as exc:
            return exc.code, None

    fetch = transport or fetch
    results = []
    def require(label, condition):
        results.append({'check': label, 'passed': bool(condition)})
        return bool(condition)

    status, health = fetch('/api/health')
    if not require('service_health', status == 200 and isinstance(health, dict) and health.get('ok') is True and health.get('service') == 'leafreef'):
        return results
    status, _ = fetch('/api/admin/data')
    if not require('admin_requires_login', status == 401):
        return results
    status, admin = fetch('/api/admin/data', True)
    if not require('admin_connection', status == 200 and isinstance(admin, dict) and isinstance(admin.get('products'), list)):
        return results
    require('preview_checkout_gate_closed', admin.get('launch_gate_open') is False)
    status, catalog = fetch('/api/catalog')
    if not require('store_connection', status == 200 and isinstance(catalog, dict) and isinstance(catalog.get('products'), list)):
        return results
    require('store_intake_closed', catalog.get('shop_active') is False)
    # Public catalog is a subset; hidden/archived categories and products may be omitted.
    known = {p.get('id') for p in admin['products'] if isinstance(p, dict)}
    require('catalog_linked_to_admin', all(isinstance(p, dict) and p.get('id') in known for p in catalog['products']))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:8088')
    args = parser.parse_args()
    try:
        results = check_preview(args.url, os.getenv('ADMIN_USER', ''), os.getenv('ADMIN_PASSWORD', ''))
    except (ValueError, OSError, URLError):
        parser.exit(1, 'FAIL: connection/configuration check failed; verify origin, HTTPS and environment credentials. No data changed.\n')
    for row in results:
        print(('PASS' if row['passed'] else 'FAIL') + ': ' + row['check'])
    raise SystemExit(0 if results and all(r['passed'] for r in results) else 1)


if __name__ == '__main__':
    main()
