"""Manual PostgreSQL runtime gates, no production database or payment calls."""
import pytest
from fastapi.testclient import TestClient
from app import main as m, database as d
from test_checkout import client, AUTH, order

@pytest.mark.parametrize('checkout',[False,True])
def test_explicit_manual_mode_allows_checkout_gate(checkout):
    d.validate_preview('postgres-manual','postgresql://localhost/test','leafreef_test',checkout,False,'')

@pytest.mark.parametrize('changes',[{'url':''},{'schema':'public'},{'payment_key':'sk_test_x'},{'payment_key':'sk_live_x'},{'live_payments':True}])
def test_manual_mode_rejects_unsafe_configuration(changes):
    args=dict(backend='postgres-manual',url='postgresql://localhost/test',schema='leafreef_test',checkout=True,live_payments=False,payment_key='');args.update(changes)
    with pytest.raises(RuntimeError):d.validate_preview(**args)

def test_manual_mode_blocks_provider_before_any_database_or_network(client,monkeypatch):
    monkeypatch.setattr(m,'DB_BACKEND','postgres-manual')
    def forbidden():raise AssertionError('Database must not be reached')
    monkeypatch.setattr(m,'db',forbidden)
    assert client.post('/api/checkout',json=order('missing','moyasar')).status_code==409
    payload=dict(shop_active=False,whatsapp_active=False,bank_active=False,moyasar_active=True,minimum_halalas=0)
    assert client.put('/api/admin/config',auth=AUTH,json=payload).status_code==409
    import asyncio
    with pytest.raises(m.HTTPException) as error:asyncio.run(m.moyasar_call('GET','/anything'))
    assert error.value.status_code==409

def test_manual_schema_checks_do_not_seed_or_write():
    class Conn:
        def __init__(self,active,electronic):self.active=active;self.electronic=electronic;self.sql=[]
        def execute(self,sql):
            self.sql.append(sql);self.last=sql;return self
        def fetchall(self):
            from app.pg_migrations import ADMIN_USER_COLUMNS, CRITICAL_ORDER_COLUMNS
            if "table_name='orders'" in self.last:
                return [{'column_name':c} for c in CRITICAL_ORDER_COLUMNS]
            if "table_name='admin_users'" in self.last:
                return [{'column_name':c} for c in ADMIN_USER_COLUMNS]
            if "table_name='audit_log'" in self.last:
                return [{'column_name':c} for c in ('actor','ip')]
            return []
        def fetchone(self):
            if 'is_identity' in self.last:return {'is_identity':'YES'}
            return {'value': self.electronic if 'moyasar_active' in self.last else self.active}
    for active in ('0','1'):
        conn=Conn(active,'0');d.verify_preview_schema(conn,require_closed=False)
        assert all(s.startswith('SELECT') for s in conn.sql)
    with pytest.raises(RuntimeError):d.verify_preview_schema(Conn('1','0'))
    with pytest.raises(RuntimeError):d.verify_preview_schema(Conn('0','1'),require_closed=False)
