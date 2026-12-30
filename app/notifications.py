"""Durable owner notifications using immutable order events, with no schema change.

Provider acceptance is not delivery. Ambiguous sends stop for review instead of
retrying blindly. No provider response body, credential or customer PII is stored.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import time
from urllib.parse import urlsplit
import uuid

import httpx
from . import admin_auth
from . import database

EVENT = 'owner_whatsapp_notification'
MAX_ATTEMPTS = 3
LEASE_SECONDS = 120


def enabled():
    return os.getenv('LEAFREEF_WHATSAPP_NOTIFY_ENABLED', '0') == '1'


@dataclass(frozen=True)
class Settings:
    version: str
    sender: str
    recipient: str
    template: str
    language: str
    token: str = field(repr=False)
    admin_url: str

    @classmethod
    def load(cls):
        value = cls(*(os.getenv(k, '') for k in (
            'WHATSAPP_API_VERSION', 'WHATSAPP_PHONE_NUMBER_ID',
            'WHATSAPP_OWNER_PHONE', 'WHATSAPP_ORDER_TEMPLATE',
            'WHATSAPP_TEMPLATE_LANGUAGE', 'WHATSAPP_ACCESS_TOKEN')),
            admin_url=os.getenv('PUBLIC_URL', '').rstrip('/')+'/admin')
        url = urlsplit(value.admin_url)
        valid = (re.fullmatch(r'v[0-9]{2,3}\.[0-9]{1,2}', value.version)
                 and re.fullmatch(r'[0-9]{5,30}', value.sender)
                 and re.fullmatch(r'9665[0-9]{8}', value.recipient)
                 and re.fullmatch(r'[a-z0-9_]{1,100}', value.template)
                 and re.fullmatch(r'[a-z]{2}(?:_[A-Z]{2})?', value.language)
                 and 16 <= len(value.token) <= 4096
                 and url.scheme == 'https' and url.hostname
                 and not url.username and not url.password
                 and not url.query and not url.fragment)
        if not valid:
            raise ValueError('WhatsApp notification configuration is incomplete')
        return value


def append(conn, oid, state, meta, previous=''):
    actor, ip = admin_auth.current_actor()
    conn.execute('INSERT INTO order_events(order_id,created,event_type,previous,current,note,actor,ip) VALUES (?,?,?,?,?,?,?,?)',
                 (oid, datetime.now(timezone.utc).isoformat(), EVENT, previous, state,
                  json.dumps(meta, separators=(',', ':')), actor, ip))


def enqueue(conn, oid):
    if enabled():
        # Called exactly once, inside the new order's transaction. Checkout retries
        # return the saved order before this point; no network work runs here.
        append(conn, oid, 'queued', {'attempt': 0, 'due': 0})


def latest(conn, oid):
    return conn.execute('SELECT current,note FROM order_events WHERE order_id=? AND event_type=? ORDER BY id DESC LIMIT 1', (oid, EVENT)).fetchone()


def claim(db, now):
    with db() as conn:
        database.begin_write(conn)
        rows = conn.execute('''SELECT e.order_id,e.current,e.note,o.total,o.fulfilment_status
            FROM order_events e JOIN orders o ON o.id=e.order_id
            WHERE e.event_type=? AND e.current IN ('queued','retry','sending')
              AND e.id=(SELECT MAX(last_event.id) FROM order_events last_event
                        WHERE last_event.order_id=e.order_id AND last_event.event_type=?)
            ORDER BY e.id LIMIT 1000''', (EVENT, EVENT)).fetchall()
        for row in rows:
            meta = json.loads(row['note'])
            if meta.get('due', 0) > now:
                continue
            if row['current'] == 'sending':
                append(conn, row['order_id'], 'unknown', {**meta, 'reason': 'lease_expired'}, 'sending')
                continue
            if row['fulfilment_status'] in ('canceled', 'delivered'):
                append(conn, row['order_id'], 'skipped', meta, row['current'])
                continue
            meta = {'attempt': meta['attempt']+1, 'due': now+LEASE_SECONDS, 'lease': uuid.uuid4().hex}
            append(conn, row['order_id'], 'sending', meta, row['current'])
            return {'id': row['order_id'], 'total': row['total'], **meta}
    return None


def finish(db, job, state, reason, now, receipt=''):
    with db() as conn:
        database.begin_write(conn)
        row = latest(conn, job['id']);meta = json.loads(row['note'])
        if row['current'] != 'sending' or meta.get('lease') != job['lease']:
            return  # An expired lease cannot overwrite a newer decision.
        if state == 'retry' and job['attempt'] >= MAX_ATTEMPTS:
            state = 'failed'
        meta = {'attempt': job['attempt'], 'due': now+60*(2**(job['attempt']-1)), 'reason': reason}
        if receipt:
            meta['receipt_hash'] = hashlib.sha256(receipt.encode()).hexdigest()[:24]
        append(conn, job['id'], state, meta, 'sending')


async def send(client, settings, job):
    body = {'messaging_product': 'whatsapp', 'to': settings.recipient, 'type': 'template',
            'template': {'name': settings.template, 'language': {'code': settings.language},
                         'components': [{'type': 'body', 'parameters': [
                             {'type': 'text', 'text': job['id']},
                             {'type': 'text', 'text': f"{job['total']//100}.{job['total']%100:02d}"},
                             {'type': 'text', 'text': settings.admin_url}]}]}}
    try:
        response = await client.post(f'https://graph.facebook.com/{settings.version}/{settings.sender}/messages',
                                     headers={'Authorization': 'Bearer '+settings.token}, json=body)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
        return 'retry', 'not_connected', ''
    except httpx.HTTPError:
        return 'unknown', 'transport_ambiguous', ''
    if response.status_code == 429:
        return 'retry', 'rate_limited', ''
    if 400 <= response.status_code < 500:
        return 'failed', 'provider_rejected', ''
    if response.status_code != 200:
        return 'unknown', 'provider_ambiguous', ''
    try:
        receipt = response.json()['messages'][0]['id']
        if not isinstance(receipt, str) or not receipt.startswith('wamid.') or len(receipt)>512:
            raise ValueError()
    except (ValueError, KeyError, IndexError, TypeError):
        return 'unknown', 'invalid_receipt', ''
    return 'accepted', 'provider_accepted', receipt


async def process(db, *, limit=20, client=None, now=None):
    if not enabled():
        return {'disabled': True, 'processed': 0}
    settings = Settings.load()  # Invalid configuration leaves the durable queue untouched.
    if not 1 <= limit <= 100:
        raise ValueError('Batch size must be from 1 to 100')
    if client is None:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15, connect=5), follow_redirects=False, trust_env=False) as owned:
            return await process(db, limit=limit, client=owned, now=now)
    processed = 0
    for _ in range(limit):
        clock = time.time() if now is None else now
        job = claim(db, clock)
        if job is None:
            break
        state, reason, receipt = await send(client, settings, job)
        finish(db, job, state, reason, time.time() if now is None else now, receipt)
        processed += 1
    return {'disabled': False, 'processed': processed}


def summary(conn):
    # No secrets, recipient numbers, leases or customer data are exposed here.
    rows = conn.execute('''SELECT e.order_id,e.created,e.current,e.note FROM order_events e
        WHERE e.event_type=? AND e.id=(SELECT MAX(last_event.id) FROM order_events last_event
            WHERE last_event.order_id=e.order_id AND last_event.event_type=?)
        ORDER BY e.id DESC LIMIT 100''', (EVENT, EVENT)).fetchall()
    return [{'id': r['order_id'], 'created': r['created'], 'state': r['current'],
             'attempt': json.loads(r['note']).get('attempt', 0)} for r in rows]
