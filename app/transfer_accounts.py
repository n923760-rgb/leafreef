"""Manual transfer destinations. No payment-provider credentials are stored here."""
import re
import uuid
from . import database
from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator

class Account(BaseModel):
    kind: str = Field(default='auto',pattern='^(auto|bank|wallet)$')
    name: str = Field(min_length=2,max_length=90)
    owner: str = Field(min_length=2,max_length=90)
    reference: str = Field(min_length=3,max_length=64)
    enabled: bool = False

    @model_validator(mode='after')
    def clean(self):
        self.name=self.name.strip();self.owner=self.owner.strip();self.reference=self.reference.strip()
        if len(self.name)<2 or len(self.owner)<2: raise ValueError('أكمل اسم الجهة والمستفيد')
        if self.kind=='auto':self.kind='bank' if self.reference.upper().startswith('SA') else 'wallet'
        if self.kind=='bank':
            self.reference=self.reference.replace(' ','').upper()
            if not re.fullmatch(r'SA\d{22}',self.reference):raise ValueError('أدخل آيبان سعودي صحيح الصيغة')
        else:
            self.reference=re.sub(r'[ +\-]','',self.reference)
            if not re.fullmatch(r'(05\d{8}|9665\d{8})',self.reference):raise ValueError('أدخل رقم المحفظة السعودي المرتبط بالجوال')
        return self

def init_schema(conn):
    conn.execute('CREATE TABLE IF NOT EXISTS transfer_accounts(id TEXT PRIMARY KEY,kind TEXT NOT NULL,name TEXT NOT NULL,owner TEXT NOT NULL,reference TEXT NOT NULL,enabled INTEGER NOT NULL DEFAULT 0)')
    cols={r['name'] for r in conn.execute('PRAGMA table_info(orders)')}
    if 'transfer_account_json' not in cols:conn.execute("ALTER TABLE orders ADD COLUMN transfer_account_json TEXT NOT NULL DEFAULT '{}'")

def list_accounts(conn,enabled_only=False):
    query='SELECT id,kind,name,owner,reference,enabled FROM transfer_accounts'
    if enabled_only:query+=' WHERE enabled=1'
    return [dict(r) for r in conn.execute(query+' ORDER BY '+database.account_order(conn))]

def available(conn,cfg):
    return list_accounts(conn,True)

def select(conn,cfg,account_id,*,accounts=None):
    accounts=available(conn,cfg) if accounts is None else accounts
    if not account_id and len(accounts)==1:return accounts[0]
    selected=next((a for a in accounts if a['id']==account_id),None)
    if not selected:raise HTTPException(409,'اختر حساب تحويل متاحًا؛ ربما تغيرت الحسابات منذ فتح الصفحة')
    return selected


def migrate_legacy(conn):
    cfg={r['key']:r['value'] for r in conn.execute('SELECT key,value FROM config')}
    if not cfg.get('bank_iban'):return
    conn.execute("INSERT INTO transfer_accounts(id,kind,name,owner,reference,enabled) VALUES ('legacy','bank',?,?,?,1) ON CONFLICT(id) DO UPDATE SET kind='bank',name=excluded.name,owner=excluded.owner,reference=excluded.reference,enabled=1",
                 (cfg.get('bank_name') or 'الحساب السابق',cfg.get('bank_owner') or 'المستفيد',cfg['bank_iban']))
    conn.execute("UPDATE config SET value='' WHERE key IN ('bank_name','bank_owner','bank_iban')")
