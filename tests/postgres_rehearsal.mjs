// Optional integration runner. Module path is supplied by the test environment.
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import assert from 'node:assert/strict';

const { PGlite } = await import(pathToFileURL(process.env.LEAFREEF_PGLITE_MODULE).href);
const fixture = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const sql = readFileSync(process.argv[3], 'utf8');
const db = new PGlite();
const quote = value => '"' + value.replaceAll('"', '""') + '"';
const schema = quote(fixture.schema);
try {
  await db.exec(sql);
  for (const [table, expected] of Object.entries(fixture.tables)) {
    const columns = expected.columns.map((name, i) => expected.types[i] === 'INTEGER' ? `${quote(name)}::text AS ${quote(name)}` : quote(name));
    const result = await db.query(`SELECT ${columns.join(',')} FROM ${schema}.${quote(table)}`);
    // Compare SQLite's typed values; bigint decoding must remain exact.
    const actual = result.rows.map(row => expected.columns.map((name, i) => {
      const value = row[name];
      return expected.types[i] === 'INTEGER' && value !== null ? String(value) : value;
    }));
    const normalize = rows => rows.map(row => JSON.stringify(row)).sort();
    assert.deepEqual(normalize(actual), normalize(expected.rows), table);
  }
  const accounts = await db.query(`SELECT id,legacy_rowid::text AS position FROM ${schema}.transfer_accounts ORDER BY legacy_rowid`);
  assert.deepEqual(accounts.rows.map(row => [row.id, row.position]), fixture.account_order);
  const sequenceTable = `${schema}.order_events`;
  const max = (await db.query(`SELECT COALESCE(max(id),0)::text AS value FROM ${sequenceTable}`)).rows[0].value;
  const created = await db.query(`INSERT INTO ${sequenceTable}(order_id,created,event_type,previous,current,note) VALUES ($1,'test','admin_note','','','test') RETURNING id::text`, [fixture.order_id]);
  assert(BigInt(created.rows[0].id) > BigInt(max));
  const auditMax = (await db.query(`SELECT COALESCE(max(id),0)::text AS value FROM ${schema}.audit_log`)).rows[0].value;
  const audit = await db.query(`INSERT INTO ${schema}.audit_log(created,action,target) VALUES ('test','test','test') RETURNING id::text`);
  assert(BigInt(audit.rows[0].id) > BigInt(auditMax));
  assert(BigInt(audit.rows[0].id) > BigInt(fixture.audit_watermark));
  await assert.rejects(db.exec(sql), error => error.code === '42P06');
  await db.exec('ROLLBACK');
  assert.equal((await db.query(`SELECT count(*)::text AS value FROM ${schema}.orders`)).rows[0].value, '1');

  // Import failures cannot publish a partial schema or alter the previous import.
  const broken = sql.replace('COMMIT;', `INSERT INTO ${schema}.orders(id) VALUES ('bad');\nCOMMIT;`)
    .replaceAll(quote(fixture.schema), '"leafreef_broken"');
  await assert.rejects(db.exec(broken));
  await db.exec('ROLLBACK');
  assert.equal((await db.query("SELECT count(*)::text AS value FROM information_schema.schemata WHERE schema_name='leafreef_broken'")).rows[0].value, '0');
  assert.equal((await db.query(`SELECT count(*)::text AS value FROM ${schema}.orders`)).rows[0].value, '1');

  await assert.rejects(db.query(`INSERT INTO ${sequenceTable}(order_id,created,event_type,previous,current) VALUES ('missing','test','test','','')`), error => error.code === '23503');
  await assert.rejects(db.query(`INSERT INTO ${schema}.stock_reservations(order_id,product_id,variant_id,quantity,state) VALUES ($1,'BAS-ONI-150','bad',0,'held')`, [fixture.order_id]), error => error.code === '23514');
  await assert.rejects(db.query(`INSERT INTO ${schema}.orders SELECT * FROM ${schema}.orders`), error => error.code === '23505');
  console.log('PASS: imported values, identities, duplicate refusal, constraints and rollback');
} finally {
  await db.close();
}
