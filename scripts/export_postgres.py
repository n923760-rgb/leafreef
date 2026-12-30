#!/usr/bin/env python3
"""Export a SQLite snapshot into a new PostgreSQL schema. No target connection."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import re
import sqlite3
import tempfile

TABLES = ('categories','products','zones','config','orders','order_events','audit_log',
          'stock_reservations','transfer_accounts','product_create_requests','checkout_requests','admin_users')
# Keep in sync with app.pg_migrations.CRITICAL_ORDER_COLUMNS (migrations
# 003+004+005): an export without these columns imports a schema the
# application refuses to start on, so refuse here instead of publishing
# an unusable rehearsal.
CRITICAL_ORDER_COLUMNS = ('payment_mode','reservation_expires_at',
                          'reservation_expiry_retry_at','phone_normalized',
                          'delivery_date','delivery_window_start',
                          'delivery_window_end','delivery_city',
                          'payment_id','refund_status','refunded_halalas',
                          'refund_pending_halalas','refund_claimed_at',
                          'created_epoch_us','delivered_epoch_us')


def identifier(value):
    if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]{0,62}', value):
        raise ValueError('Unsupported identifier')
    return '"' + value + '"'


def literal(value):
    if value is None:
        return 'NULL'
    if type(value) is int and -(2**63) <= value < 2**63:
        return str(value)
    if isinstance(value, str) and '\x00' not in value:
        return "convert_from(decode('" + value.encode('utf-8').hex() + "','hex'),'UTF8')"
    raise ValueError('Unsupported value or integer range')


# CHECK expressions transferable to PostgreSQL verbatim: column names,
# integer/string literals, comparisons, IN lists, IS [NOT] NULL and
# AND/OR/NOT. Anything else (functions, subqueries, casts) is refused
# rather than silently dropped, so an export never weakens the schema.
_CHECK_TOKEN = re.compile(
    r"\s*(?:'(?:[^']|'')*'|-?\d+|[A-Za-z_][A-Za-z0-9_]*|<=|>=|<>|!=|=|<|>|\(|\)|,)")
_CHECK_KEYWORDS = {'IN', 'IS', 'NOT', 'NULL', 'AND', 'OR'}


def check_expressions(sql):
    """Every CHECK(...) expression in a SQLite CREATE TABLE statement."""
    expressions = []
    for match in re.finditer(r'\bCHECK\s*\(', sql or '', re.I):
        depth, index, quote = 1, match.end(), None
        while index < len(sql) and depth:
            char = sql[index]
            if quote:
                if char == quote:
                    if index + 1 < len(sql) and sql[index + 1] == quote:
                        index += 1
                    else:
                        quote = None
            elif char in ("'", '"'):
                quote = char
            elif char == '(':
                depth += 1
            elif char == ')':
                depth -= 1
            index += 1
        if depth:
            raise ValueError('Unbalanced CHECK constraint requires review')
        expressions.append(sql[match.end():index - 1].strip())
    return expressions


def validate_check(expression, columns):
    """Refuse CHECK expressions outside the portable subset above."""
    position = 0
    while position < len(expression):
        match = _CHECK_TOKEN.match(expression, position)
        if not match:
            raise ValueError('Unsupported CHECK constraint requires review')
        token = match.group(0).strip()
        position = match.end()
        if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', token):
            if token.upper() in _CHECK_KEYWORDS:
                continue
            if token not in columns:
                raise ValueError('CHECK constraint references unknown column')
    return expression


def schema_statements(conn, schema):
    prefix = identifier(schema) + '.'
    actual = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    if actual != set(TABLES):
        raise ValueError('Unexpected source tables; upgrade/review the source schema first')
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view') LIMIT 1").fetchone():
        raise ValueError('Source triggers/views require review')
    order_columns = {r[1] for r in conn.execute('PRAGMA table_info(' + identifier('orders') + ')')}
    missing = [c for c in CRITICAL_ORDER_COLUMNS if c not in order_columns]
    if missing:
        raise ValueError('Source orders table is missing reservation/payment/delivery columns: '
                         + ','.join(missing)
                         + '; start the current application once against this database '
                           '(SQLite adds them in place) before exporting')
    columns = {}
    identities = []
    statements = ['BEGIN;', "SET LOCAL standard_conforming_strings=on;", 'CREATE SCHEMA ' + identifier(schema) + ';']
    for table in TABLES:
        info = conn.execute('PRAGMA table_info(' + identifier(table) + ')').fetchall()
        columns[table] = [r[1] for r in info]
        declarations = []
        pk = [r[1] for r in sorted(info, key=lambda r:r[5]) if r[5]]
        if not pk:
            raise ValueError('Source table requires a primary key')
        for _, name, kind, required, default, primary in info:
            if kind not in ('TEXT','INTEGER'):
                raise ValueError('Unsupported source column type')
            identity = table in ('order_events','audit_log') and name == 'id'
            declaration = identifier(name) + (' BIGINT' if kind == 'INTEGER' else ' TEXT')
            if identity:
                declaration += ' GENERATED BY DEFAULT AS IDENTITY'
                identities.append(table)
            if required or primary:
                declaration += ' NOT NULL'
            if default is not None:
                if not re.fullmatch(r"-?\d+|'(?:[^']|'')*'", default):
                    raise ValueError('Unsupported source default')
                declaration += ' DEFAULT ' + default
            declarations.append(declaration)
        declarations.append('PRIMARY KEY (' + ','.join(map(identifier,pk)) + ')')
        for fk in conn.execute('PRAGMA foreign_key_list(' + identifier(table) + ')'):
            _, sequence, target, source_col, target_col, update, delete, _ = fk
            if target not in TABLES or sequence != 0 or update != 'NO ACTION' or delete != 'NO ACTION':
                raise ValueError('Unsupported foreign key')
            declarations.append('FOREIGN KEY ('+identifier(source_col)+') REFERENCES '+prefix+identifier(target)+' ('+identifier(target_col)+')')
        # Transfer every source CHECK (fresh-schema hardening constraints
        # included) instead of dropping them on the floor; the portable
        # subset is validated and anything else refuses the export.
        source_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
            (table,)).fetchone()[0]
        for expression in check_expressions(source_sql):
            declarations.append(
                'CHECK (' + validate_check(expression, set(columns[table])) + ')')
        if table == 'transfer_accounts':
            # Preserve the source insertion order used by the current SQLite app.
            declarations.append('legacy_rowid BIGINT GENERATED BY DEFAULT AS IDENTITY NOT NULL UNIQUE')
        statements.append('CREATE TABLE ' + prefix + identifier(table) + ' (' + ','.join(declarations) + ');')
        for index, row in enumerate(conn.execute('PRAGMA index_list(' + identifier(table) + ')')):
            _, name, unique, origin, partial = row
            if origin == 'pk':
                continue
            if partial:
                raise ValueError('Partial indexes require review')
            indexed = [r for r in conn.execute('PRAGMA index_xinfo(' + identifier(name) + ')') if r[5]]
            if any(r[2] is None or r[4] != 'BINARY' for r in indexed):
                raise ValueError('Expression/collation index requires review')
            items = ','.join(identifier(r[2])+(' DESC' if r[3] else '') for r in indexed)
            statements.append('CREATE '+('UNIQUE ' if unique else '')+'INDEX '+identifier('migr_'+table+'_'+str(index))+' ON '+prefix+identifier(table)+' ('+items+');')
    return statements, columns, identities


def export_postgres(database, output, schema='leafreef_import'):
    identifier(schema)
    if not schema.startswith('leafreef_'):
        raise ValueError('Use a new leafreef_ schema name')
    source, output = Path(database), Path(output)
    if not source.is_file() or source.is_symlink() or (source.parent/'RESTORE_INCOMPLETE').exists():
        raise ValueError('Source database missing or unsafe')
    output.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    with tempfile.TemporaryDirectory(prefix='.leafreef-pg-', dir=output.parent) as tmp:
        snapshot = Path(tmp)/'snapshot.db'
        with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as original, closing(sqlite3.connect(snapshot)) as conn:
            original.backup(conn)
            if conn.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or conn.execute('PRAGMA foreign_key_check').fetchone():
                raise ValueError('Source integrity check failed')
            statements, columns, identities = schema_statements(conn, schema)
            staging = Path(tmp)/'export.sql'
            with staging.open('x',encoding='utf-8') as out:
                out.write('-- Leaf reef migration rehearsal; application PostgreSQL runtime is not enabled.\n')
                out.write('-- Private data: keep this file outside public directories.\n')
                out.write('\n'.join(statements)+'\n')
                for table in TABLES:
                    names = columns[table]
                    selected = ','.join(map(identifier,names))
                    if table == 'transfer_accounts':
                        selected += ',rowid'
                    target_names = names + (['legacy_rowid'] if table == 'transfer_accounts' else [])
                    count = 0
                    for row in conn.execute('SELECT '+selected+' FROM '+identifier(table)):
                        values = list(row)
                        if table == 'config' and values[names.index('key')] == 'shop_active':
                            values[names.index('value')] = '0'
                        for col, value in zip(conn.execute('PRAGMA table_info('+identifier(table)+')'), values):
                            if value is not None and ((col[2] == 'INTEGER' and type(value) is not int) or (col[2] == 'TEXT' and not isinstance(value,str))):
                                raise ValueError('Source value type mismatch')
                        out.write('INSERT INTO '+identifier(schema)+'.'+identifier(table)+' ('+','.join(map(identifier,target_names))+') VALUES ('+','.join(map(literal,values))+');\n')
                        count += 1
                    counts[table] = count
                    out.write('DO $$ BEGIN IF (SELECT count(*) FROM '+identifier(schema)+'.'+identifier(table)+') <> '+str(count)+" THEN RAISE EXCEPTION 'Migration count mismatch'; END IF; END $$;\n")
                for table in identities:
                    qualified = identifier(schema)+'.'+identifier(table)
                    highest=conn.execute('SELECT COALESCE(MAX(id),0) FROM '+identifier(table)).fetchone()[0]
                    sequence=conn.execute('SELECT seq FROM sqlite_sequence WHERE name=?',(table,)).fetchone()
                    watermark=sequence[0] if sequence else 0
                    if type(watermark) is not int:
                        raise ValueError('Invalid source sequence')
                    next_id=max(highest,watermark,0)+1
                    literal(next_id)  # Reject exhausted BIGINT identities before publishing.
                    # Names were validated and contain no quote characters.
                    out.write("SELECT setval(pg_get_serial_sequence('"+qualified+"','id'), "+str(next_id)+", false);\n")
                account_next=conn.execute('SELECT COALESCE(MAX(rowid),0)+1 FROM transfer_accounts').fetchone()[0]
                literal(account_next)
                qualified=identifier(schema)+'.'+identifier('transfer_accounts')
                out.write("SELECT setval(pg_get_serial_sequence('"+qualified+"','legacy_rowid'), "+str(max(account_next,1))+", false);\n")
                out.write('COMMIT;\n')
            staging.chmod(0o600)
            os.link(staging, output)  # No-clobber publication, including symlinks.
    return counts


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',required=True)
    parser.add_argument('--output',required=True)
    parser.add_argument('--schema',default='leafreef_import')
    args=parser.parse_args()
    try:
        counts=export_postgres(args.database,args.output,args.schema)
    except (OSError,ValueError,sqlite3.Error):
        parser.exit(1,'FAILED: source/schema/output validation; no source data changed.\n')
    print('OK: PostgreSQL rehearsal SQL exported; '+str(len(counts))+' tables. Source unchanged; target intake closed.')


if __name__ == '__main__':
    main()
