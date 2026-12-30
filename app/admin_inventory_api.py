"""Auditable stock movements for the admin catalog.

Kept outside app/main.py so the standing project policy can review it as a
normal application module while the owner-only production entrypoint remains
untouched.
"""
from datetime import datetime, timezone
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from . import admin_auth
from . import database
from . import options as product_options
from . import storefront_appearance


class StockAdjustment(BaseModel):
    operation_id: str = Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9._:-]{7,79}$')
    variant_id: str = Field(default='default', pattern=r'^[A-Za-z0-9_-]{1,40}$')
    delta: int = Field(ge=-1000000, le=1000000)
    reason: Literal['receipt', 'waste', 'correction', 'return']
    note: str = Field(default='', max_length=200)

    @model_validator(mode='after')
    def nonzero(self):
        if self.delta == 0:
            raise ValueError('يجب أن تكون كمية التعديل أكبر من صفر أو أصغر من صفر')
        return self


def _audit(conn, action, target, before, after):
    actor, ip = admin_auth.current_actor()
    if isinstance(after, dict):
        after = {**after, '_actor': actor, '_ip': ip}
    conn.execute(
        'INSERT INTO audit_log (created,action,target,before_json,after_json,actor,ip) VALUES (?,?,?,?,?,?,?)',
        (datetime.now(timezone.utc).isoformat(), action, target,
         json.dumps(before, ensure_ascii=False) if before is not None else None,
         json.dumps(after, ensure_ascii=False) if after is not None else None,
         actor, ip),
    )


class AppearanceProofEdit(BaseModel):
    first: str = Field(default='', max_length=60)
    second: str = Field(default='', max_length=60)


class AppearanceCopyEdit(BaseModel):
    eyebrow: str = Field(default='', max_length=40)
    headline: str = Field(default='', max_length=80)
    subtitle: str = Field(default='', max_length=100)
    tagline: str = Field(default='', max_length=60)
    category_style: str = Field(default='images', max_length=10)
    footnote: str = Field(default='', max_length=160)


def make_inventory_router(db, auth):
    router = APIRouter(dependencies=[Depends(auth)])

    @router.put('/api/admin/appearance/proof')
    def update_appearance_proof(edit: AppearanceProofEdit, revision: str):
        first = edit.first.strip()
        second = edit.second.strip()
        with db() as conn:
            database.begin_write(conn)
            doc = storefront_appearance.checked(conn, revision)
            before = dict(doc['hero'])
            doc['hero']['proof'] = {'first': first, 'second': second}
            _audit(conn, 'appearance_proof_updated', 'hero', before, doc['hero'])
            return storefront_appearance.save(conn, doc)

    @router.put('/api/admin/appearance/copy')
    def update_appearance_copy(edit: AppearanceCopyEdit, revision: str):
        values = {key: getattr(edit, key).strip()
                  for key in ('eyebrow', 'headline', 'subtitle', 'tagline', 'category_style', 'footnote')}
        with db() as conn:
            database.begin_write(conn)
            doc = storefront_appearance.checked(conn, revision)
            before = dict(doc['hero'])
            doc['hero']['copy'] = values
            _audit(conn, 'appearance_copy_updated', 'hero', before, doc['hero'])
            return storefront_appearance.save(conn, doc)

    @router.post('/api/admin/products/{product_id}/stock-adjustment')
    def adjust_product_stock(product_id: str, value: StockAdjustment):
        """Append an auditable stock movement without changing order snapshots."""
        with db() as conn:
            database.begin_write(conn)
            old = conn.execute(
                'SELECT * FROM products WHERE id=? AND archived=0', (product_id,)
            ).fetchone()
            if not old:
                raise HTTPException(404)
            cfg = product_options.read_options(old)
            for previous in conn.execute(
                "SELECT before_json,after_json FROM audit_log "
                "WHERE action='inventory_adjusted' AND target=? ORDER BY id DESC",
                (product_id,),
            ).fetchall():
                try:
                    prior = json.loads(previous['after_json'] or '{}')
                except (TypeError, ValueError):
                    continue
                if prior.get('operation_id') != value.operation_id:
                    continue
                if (prior.get('variant_id'), prior.get('delta'), prior.get('reason')) != (
                    value.variant_id, value.delta, value.reason
                ):
                    raise HTTPException(409, 'معرّف الحركة مستخدم لحركة مخزون مختلفة')
                return {
                    'ok': True,
                    'variant_id': value.variant_id,
                    'stock': prior.get('stock'),
                    'revision': cfg.get('revision'),
                    'replayed': True,
                }
            if value.variant_id == 'default':
                if cfg.get('package_mode') == 'explicit':
                    raise HTTPException(409, 'المنتج يستخدم عبوات صريحة؛ اختر العبوة المحددة')
                current = cfg.get('stock')
                label = 'العبوة الأساسية'
            else:
                variant = next(
                    (v for v in cfg.get('variants', []) if v.get('id') == value.variant_id),
                    None,
                )
                if not variant:
                    raise HTTPException(409, 'العبوة المحددة غير موجودة')
                current = variant.get('stock')
                label = variant.get('name') or value.variant_id
            if current is None:
                raise HTTPException(409, 'هذه العبوة لا تتبع المخزون؛ فعّل تتبع الكمية أولًا')
            if value.delta < 0 and value.reason in ('receipt', 'return'):
                raise HTTPException(400, 'لا يمكن تسجيل استلام أو مرتجع بكمية سالبة')
            if value.delta > 0 and value.reason in ('waste',):
                raise HTTPException(400, 'لا يمكن تسجيل هدر بكمية موجبة')
            new_stock = current + value.delta
            if new_stock < 0 or new_stock > 1000000:
                raise HTTPException(409, 'الكمية الناتجة خارج نطاق المخزون المسموح')
            if value.variant_id == 'default':
                cfg['stock'] = new_stock
            else:
                next(
                    v for v in cfg['variants'] if v['id'] == value.variant_id
                )['stock'] = new_stock
            product_options.write_options(conn, product_id, cfg)
            before = {
                'operation_id': value.operation_id,
                'variant_id': value.variant_id,
                'variant_name': label,
                'stock': current,
                'delta': value.delta,
                'reason': value.reason,
                'note': value.note.strip(),
            }
            after = {
                'operation_id': value.operation_id,
                'variant_id': value.variant_id,
                'variant_name': label,
                'stock': new_stock,
                'delta': value.delta,
                'reason': value.reason,
                'note': value.note.strip(),
            }
            _audit(conn, 'inventory_adjusted', product_id, before, after)
        return {
            'ok': True,
            'variant_id': value.variant_id,
            'stock': new_stock,
            'revision': cfg['revision'],
        }

    return router
