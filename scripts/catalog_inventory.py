#!/usr/bin/env python3
"""Read-only catalog inventory for Leaf reef; prints category/product data without customer info."""
import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import sys


def read_sqlite(path):
    path = Path(path)
    if not path.is_file():
        raise ValueError('Database file is unavailable')
    connection = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def read_postgres(url, schema):
    if not re.fullmatch(r'leafreef_[a-z][a-z0-9_]{0,53}', schema):
        raise ValueError('Unexpected PostgreSQL schema name')
    import psycopg
    from psycopg.rows import dict_row
    connection = psycopg.connect(url, row_factory=dict_row, connect_timeout=5)
    connection.read_only = True
    connection.execute("SELECT set_config('search_path', %s, true)", ('"' + schema + '",pg_catalog',))
    return connection


def catalog_inventory(connection):
    rows = lambda query: [dict(row) for row in connection.execute(query)]
    archived_row = next((r for r in rows("SELECT value FROM config WHERE key='archived_categories'")), None)
    try:
        archived = set(json.loads(archived_row['value'])) if archived_row else set()
    except (TypeError, ValueError):
        raise ValueError('Invalid category archive metadata') from None
    categories = rows('SELECT id,name,sort,enabled FROM categories ORDER BY sort,id')
    products = rows(
        'SELECT id,cat,name,weight,unit,price_halalas,enabled,archived,price_approved,options_json '
        'FROM products ORDER BY cat,id'
    )
    by_category = {}
    for item in categories:
        by_category[item['id']] = {
            'id': item['id'], 'name': item['name'], 'sort': item['sort'],
            'enabled': bool(item['enabled']), 'archived': item['id'] in archived,
            'products': [],
        }
    for product in products:
        target = by_category.get(product['cat'])
        if target is None:
            continue
        try:
            options = json.loads(product.get('options_json') or '{}')
        except (TypeError, ValueError):
            options = {}
        variants = options.get('variants') if isinstance(options, dict) else None
        target['products'].append({
            'id': product['id'], 'name': product['name'], 'weight': product['weight'], 'unit': product['unit'],
            'enabled': bool(product['enabled']), 'archived': bool(product['archived']),
            'price_approved': bool(product['price_approved']),
            'price_halalas': product['price_halalas'],
            'options_present': bool(options) if isinstance(options, dict) else False,
            'variant_count': len(variants) if isinstance(variants, list) else 0,
            'has_enabled_variant': bool(isinstance(variants, list) and any(
                isinstance(v, dict) and v.get('enabled') for v in variants)),
        })
    report_categories = []
    for item in by_category.values():
        products_in = item['products']
        live_category = item['enabled'] and not item['archived']
        item['counts'] = {
            'total': len(products_in),
            'active': sum(1 for p in products_in if live_category and p['enabled'] and not p['archived']),
            'disabled': sum(1 for p in products_in if not p['enabled'] and not p['archived']),
            'archived': sum(1 for p in products_in if p['archived']),
            'approved_price': sum(1 for p in products_in if p['price_approved']),
        }
        report_categories.append(item)
    basics = by_category.get('basics')
    proposals = {
        'basics_to_cut': [p['id'] for p in basics['products']] if basics else [],
        'empty_categories': [c['id'] for c in report_categories if c['counts']['total'] == 0],
        'hidden_categories': [c['id'] for c in report_categories if not c['enabled'] or c['archived']],
    }
    return {
        'read_only': True,
        'category_count': len(report_categories),
        'product_count': sum(c['counts']['total'] for c in report_categories),
        'categories': report_categories,
        'proposals': proposals,
    }


def markdown(report):
    lines = ['| القسم | id | ظاهر | مؤرشف | الإجمالي | نشط | معطل | مؤرشف | سعر معتمد |',
             '|---|---|---|---|---|---|---|---|---|']
    for c in report['categories']:
        n = c['counts']
        lines.append(f"| {c['name']} | {c['id']} | {'نعم' if c['enabled'] else 'لا'} | "
                     f"{'نعم' if c['archived'] else 'لا'} | {n['total']} | {n['active']} | "
                     f"{n['disabled']} | {n['archived']} | {n['approved_price']} |")
    for c in report['categories']:
        lines.append('')
        lines.append(f"### {c['name']} ({c['id']})")
        for p in c['products']:
            flags = []
            if p['enabled']:
                flags.append('مفعل')
            if p['archived']:
                flags.append('مؤرشف')
            if not p['price_approved']:
                flags.append('سعر غير معتمد')
            lines.append(f"- {p['id']} — {p['name']} — {p['weight']} {p['unit']} — " + '، '.join(flags or ['مسودة']))
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sqlite', type=Path)
    parser.add_argument('--postgres-url')
    parser.add_argument('--schema', default=os.getenv('LEAFREEF_PG_SCHEMA', 'leafreef_import'))
    parser.add_argument('--format', choices=('json', 'markdown'), default='json')
    args = parser.parse_args()
    url = args.postgres_url or os.getenv('LEAFREEF_DATABASE_URL', '')
    try:
        if args.sqlite:
            connection = read_sqlite(args.sqlite)
        elif url:
            connection = read_postgres(url, args.schema)
        else:
            path = Path(os.getenv('LEAFREEF_DB', str(Path(__file__).resolve().parent.parent / 'data' / 'leafreef.db')))
            connection = read_sqlite(path)
        try:
            report = catalog_inventory(connection)
        finally:
            connection.close()
    except Exception:
        parser.exit(1, 'Catalog inventory failed; private diagnostics withheld\n')
    if args.format == 'markdown':
        print(markdown(report))
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
