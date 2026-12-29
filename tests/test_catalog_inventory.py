import json
import sqlite3

from scripts.catalog_inventory import catalog_inventory, markdown, read_sqlite


def make_db(path):
    conn = sqlite3.connect(path)
    conn.executescript('''
        CREATE TABLE categories(id TEXT PRIMARY KEY, name TEXT, sort INTEGER, enabled INTEGER);
        CREATE TABLE products(id TEXT PRIMARY KEY, cat TEXT, name TEXT, weight INTEGER, unit TEXT,
            price_halalas INTEGER, enabled INTEGER, archived INTEGER, price_approved INTEGER, options_json TEXT);
        CREATE TABLE config(key TEXT PRIMARY KEY, value TEXT);
        INSERT INTO categories VALUES ('basics','أساسيات الطبخ',1,1);
        INSERT INTO categories VALUES ('cut','خضار مقطعة ومجهزة',2,1);
        INSERT INTO categories VALUES ('dates','التمور والمكسرات',3,0);
        INSERT INTO config VALUES ('archived_categories','[]');
        INSERT INTO products VALUES ('ONI','basics','بصل أحمر مقطع',150,'جم',550,1,0,1,'{}');
        INSERT INTO products VALUES ('OLD','basics','قديم',150,'جم',0,0,1,0,'{}');
        INSERT INTO products VALUES ('TOM','cut','طماطم مقطعة',300,'جم',700,1,0,1,'{"variants":[{"id":"v1","enabled":true}]}');
        INSERT INTO products VALUES ('TMP','dates','تمر',500,'جم',0,0,0,0,'');
    ''')
    conn.commit()
    conn.close()


def test_readonly_inventory_counts_and_archived(tmp_path):
    path = tmp_path / 'store.db'
    make_db(path)
    connection = read_sqlite(path)
    report = catalog_inventory(connection)
    connection.close()
    assert report['read_only'] and report['category_count'] == 3 and report['product_count'] == 4
    cats = {c['id']: c for c in report['categories']}
    assert cats['basics']['counts'] == {'total': 2, 'active': 1, 'disabled': 0, 'archived': 1, 'approved_price': 1}
    assert cats['cut']['products'][0]['has_enabled_variant'] is True
    assert cats['dates']['enabled'] is False
    assert report['proposals']['basics_to_cut'] == ['OLD', 'ONI']
    assert report['proposals']['empty_categories'] == [] and 'dates' in report['proposals']['hidden_categories']


def test_archived_category_metadata_and_markdown(tmp_path):
    path = tmp_path / 'store.db'
    make_db(path)
    conn = sqlite3.connect(path)
    conn.execute("UPDATE config SET value='[\"cut\"]' WHERE key='archived_categories'")
    conn.commit()
    conn.close()
    connection = read_sqlite(path)
    report = catalog_inventory(connection)
    connection.close()
    cats = {c['id']: c for c in report['categories']}
    assert cats['cut']['archived'] is True and cats['cut']['counts']['active'] == 0
    text = markdown(report)
    assert 'خضار مقطعة ومجهزة' in text and 'TOM' in text and 'مؤرشف' in text


def test_missing_database_file_is_rejected(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        read_sqlite(tmp_path / 'missing.db')
    assert not (tmp_path / 'missing.db').exists()
