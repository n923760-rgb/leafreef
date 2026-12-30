#!/usr/bin/env python3
"""Private online backup + isolated restore rehearsal. Never deploys or stops the app."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
import tempfile
import time
from urllib.parse import unquote, urlsplit
import uuid

TABLES = ('categories','products','zones','config','orders','order_events','audit_log',
          'stock_reservations','transfer_accounts','product_create_requests','checkout_requests','admin_users')
SUBSCRIPTION_TABLES = ('subscription_customers','subscription_contracts','subscription_cycles',
                       'subscription_deliveries','subscription_payments','subscription_events',
                       'subscription_contract_details','subscription_delivery_details',
                       'subscription_customer_tokens','subscription_stock_holds')
# Schemas installed before migration 006 carry only the first six.
LEGACY_SUBSCRIPTION_TABLES = SUBSCRIPTION_TABLES[:6]
# Created by scripts/pg_migrate.py (numbered migrations 001/003+). A schema
# that has run the migrations carries this registry; it is part of the
# backed-up state, so a migrated schema must not read as "unexpected".
OPTIONAL_TABLES = ('schema_migrations',)


def verified_tables(actual):
    names = set(actual or [])
    for allowed in (TABLES, TABLES + SUBSCRIPTION_TABLES,
                    TABLES + LEGACY_SUBSCRIPTION_TABLES,
                    TABLES + OPTIONAL_TABLES,
                    TABLES + LEGACY_SUBSCRIPTION_TABLES + OPTIONAL_TABLES,
                    TABLES + SUBSCRIPTION_TABLES + OPTIONAL_TABLES):
        if names == set(allowed):
            return allowed
    raise BackupError('Unexpected or incomplete tables in the application schema')


IMAGE_PROBE = """import hashlib,json,sys
from pathlib import Path
root=Path(sys.argv[1]);names=json.loads(sys.argv[2]);result={}
for name in names:
    path=root/name
    assert path.is_file() and not path.is_symlink()
    with path.open('rb') as source:
        result[name]=hashlib.file_digest(source,'sha256').hexdigest()
print(json.dumps(result))
"""


class BackupError(Exception):pass


def require(condition,message):
    if not condition:raise BackupError(message)


def docker_env():
    return {k:v for k,v in os.environ.items() if k not in (
        'DOCKER_HOST','DOCKER_CONTEXT','DOCKER_TLS_VERIFY','DOCKER_CERT_PATH','DOCKER_API_VERSION')}


def docker_args(*args):return ['docker','--host','unix:///var/run/docker.sock',*args]


def call(*args,stdin=None,stdout=None,timeout=120):
    try:
        result=subprocess.run(docker_args(*args),stdin=stdin,stdout=stdout or subprocess.PIPE,
            stderr=subprocess.PIPE,timeout=timeout,env=docker_env())
    except (OSError,subprocess.TimeoutExpired):
        raise BackupError('Docker operation unavailable or timed out; private diagnostics withheld') from None
    require(result.returncode==0,'Docker operation failed; private diagnostics withheld')
    return result.stdout or b''


def inspect(identifier):
    value=json.loads(call('inspect',identifier))
    require(isinstance(value,list) and len(value)==1,'Ambiguous container identity')
    return value[0]


def identity(info,project,service):
    labels=info.get('Config',{}).get('Labels') or {}
    cid=info.get('Id','')
    require(bool(re.fullmatch(r'[a-f0-9]{64}',cid)) and
            labels.get('com.docker.compose.project')==project and
            labels.get('com.docker.compose.service')==service and
            info.get('State',{}).get('Running') is True,'Leaf reef container scope mismatch')
    return cid


def environment(info):
    return dict(value.split('=',1) for value in info['Config']['Env'] if '=' in value)


def table_name(schema,name):
    require(bool(re.fullmatch(r'leafreef_[a-z][a-z0-9_]{0,53}',schema)) and name in TABLES + SUBSCRIPTION_TABLES + OPTIONAL_TABLES,'Unsafe table scope')
    return '"'+schema+'"."'+name+'"'


def summary_sql(schema,export=False,*,tables=TABLES):
    tables = verified_tables(tables)
    parts=[]
    for name in tables:
        table=table_name(schema,name)
        parts.append("'"+name+"',(SELECT json_build_object('rows',count(*),'sha256',"
            "encode(sha256(convert_to(coalesce(string_agg(row_to_json(t)::text,chr(10) "
            "ORDER BY row_to_json(t)::text COLLATE \"C\"),''),'UTF8')),'hex')) FROM "+table+' t)')
    sequences=[]
    for name,column in (('order_events','id'),('audit_log','id'),('transfer_accounts','legacy_rowid')):
        table=table_name(schema,name)
        sequences.append("coalesce((SELECT last_value FROM pg_sequences WHERE schemaname='"+schema+
            "' AND (quote_ident(schemaname)||'.'||quote_ident(sequencename))::regclass="
            "pg_get_serial_sequence('"+table+"','"+column+"')::regclass),0)>="
            '(SELECT coalesce(max("'+column+'"),0) FROM '+table+')')
    products=table_name(schema,'products');config=table_name(schema,'config')
    return ("SELECT json_build_object('schema','"+schema+"','server_major',current_setting('server_version_num')::int/10000,"
        "'readonly',current_setting('transaction_read_only')='on','tables',json_build_object("+','.join(parts)+"),"
        "'actual_tables',(SELECT json_agg(tablename ORDER BY tablename) FROM pg_tables WHERE schemaname='"+schema+"'),"
        "'sequences_ready',("+') AND ('.join(sequences)+"),'media',(SELECT coalesce(json_agg(image),'[]') FROM ("
        "SELECT image FROM "+products+" WHERE image LIKE '/media/%' UNION "
        "SELECT b->>'image' FROM jsonb_array_elements(coalesce((SELECT value::jsonb FROM "+config+
        " WHERE key='storefront_banners_v1'),'[]'::jsonb)) b WHERE coalesce(b->>'image','')!='') refs),"
        "'snapshot',"+('pg_export_snapshot()' if export else 'NULL')+");")


def pg_args(cid,user,database,tool='psql',socket='/var/run/postgresql'):
    args=['exec','-i',cid,tool,'--no-password','--host='+socket,'--username='+user,'--dbname='+database]
    if tool=='psql':args+=['-X','-q','-A','-t','--set=ON_ERROR_STOP=1']
    return args


def read_line(process,seconds=45):
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout,selectors.EVENT_READ)
        require(bool(selector.select(seconds)),'Snapshot handshake timed out')
        line=process.stdout.readline()
    require(bool(line) and len(line)<=65536,'Snapshot handshake failed')
    return json.loads(line)


def dump_snapshot(pg_id,user,database,schema,path):
    table_name(schema, TABLES[0])  # Validate before interpolating the catalog query.
    process=subprocess.Popen(docker_args(*pg_args(pg_id,user,database)),stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=docker_env())
    try:
        command=("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\n"
            "SET LOCAL statement_timeout='20s';\nSET LOCAL idle_in_transaction_session_timeout='180s';\n"+
            "SELECT coalesce(json_agg(tablename ORDER BY tablename),'[]') FROM pg_tables WHERE schemaname='"+schema+"';\n")
        process.stdin.write(command.encode());process.stdin.flush()
        tables=verified_tables(read_line(process))
        process.stdin.write((summary_sql(schema,True,tables=tables)+'\n').encode());process.stdin.flush()
        expected=read_line(process)
        require(expected['readonly'] is True and expected['server_major']==17,'Expected read-only PostgreSQL 17 snapshot')
        require(set(expected['actual_tables'])==set(tables),'Unexpected tables in the application schema')
        snapshot=expected['snapshot']
        require(bool(re.fullmatch(r'[a-fA-F0-9-]{1,80}',snapshot or '')),'Invalid snapshot identifier')
        with path.open('xb') as output:
            call(*pg_args(pg_id,user,database,'pg_dump'),'--format=custom','--no-owner','--no-acl',
                '--schema='+schema,'--snapshot='+snapshot,stdout=output)
        with path.open('rb') as source:require(source.read(5)==b'PGDMP','Invalid archive header')
        return expected
    finally:
        try:
            process.stdin.write(b'ROLLBACK;\n\\q\n');process.stdin.flush();process.stdin.close()
            process.wait(timeout=10)
        except (BrokenPipeError,OSError,subprocess.TimeoutExpired):
            process.kill();process.wait(timeout=5)
        finally:
            process.stdin.close()
            process.stdout.close()


def private_json(path,value):
    with path.open('x',encoding='utf-8') as out:json.dump(value,out,ensure_ascii=False,sort_keys=True)
    path.chmod(0o600)


def restore_rehearsal(image,dump,schema,expected,project):
    require(bool(re.fullmatch(r'sha256:[a-f0-9]{64}',image)),'Unpinned PostgreSQL image')
    memory=dict((line.split(':',1)[0],line.split(':',1)[1].strip().split()[0])
                for line in Path('/proc/meminfo').read_text().splitlines() if ':' in line)
    require(int(memory.get('MemAvailable','0'))>=1024*1024,'Insufficient available memory for the bounded rehearsal')
    token=uuid.uuid4().hex;name='leafreef-restore-'+token[:16];cid=None
    try:
        cid=call('run','--detach','--name',name,'--label','leafreef.restore.token='+token,
            '--network=none','--user=postgres','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges:true',
            '--memory=512m','--cpus=0.5','--pids-limit=128','--tmpfs=/tmp:rw,nosuid,nodev,size=536870912,mode=1777',
            '--tmpfs=/var/lib/postgresql/data:rw,nosuid,nodev,size=16777216,mode=1777',
            '--tmpfs=/var/run/postgresql:rw,nosuid,nodev,size=16777216,mode=1777',
            '--env=PGDATA=/tmp/pgdata','--env=POSTGRES_HOST_AUTH_METHOD=trust',
            '--env=POSTGRES_USER=leafreef_verify','--env=POSTGRES_DB=leafreef_verify',image,
            'postgres','-c','listen_addresses=').decode().strip()
        require(bool(re.fullmatch(r'[a-f0-9]{64}',cid)),'Restore container identity unavailable')
        deadline=time.monotonic()+60
        while True:
            try:
                require(call('exec',cid,'cat','/proc/1/comm',timeout=5).strip()==b'postgres',
                    'Waiting for final PostgreSQL process')
                call('exec',cid,'pg_isready','--host=/var/run/postgresql','--username=leafreef_verify','--dbname=leafreef_verify',timeout=5)
                break
            except BackupError:
                require(time.monotonic()<deadline,'Isolated PostgreSQL did not become ready')
                time.sleep(.5)
        with dump.open('rb') as source:
            call(*pg_args(cid,'leafreef_verify','leafreef_verify','pg_restore'),
                '--no-owner','--no-privileges','--exit-on-error','--single-transaction',stdin=source)
        actual=json.loads(call(*pg_args(cid,'leafreef_verify','leafreef_verify'),
            '--command=BEGIN READ ONLY; '+summary_sql(schema,tables=verified_tables(expected['actual_tables']))+' ROLLBACK;'))
        require(actual['readonly'] is True and actual['tables']==expected['tables'],
            'Restored table counts or content hashes do not match the exported snapshot')
        require(set(actual['actual_tables'])==set(expected['actual_tables']) and actual['sequences_ready'] is True,
            'Restored schema or identity sequences failed validation')
        info=inspect(cid)
        require(info['HostConfig']['NetworkMode']=='none' and
                all(m.get('Type')=='tmpfs' for m in info['Mounts']),
            'Unexpected restore network or host mounts')
        return {'tables_verified':len(expected['actual_tables']),'content_hashes_match':True,'identity_sequences_ready':True,
                'isolated_network':True,'source_writes_paused':False}
    finally:
        if cid and re.fullmatch(r'[a-f0-9]{64}',cid):
            info=inspect(cid)
            require(info.get('Config',{}).get('Labels',{}).get('leafreef.restore.token')==token,
                'Restore cleanup scope mismatch; no container removed')
            call('rm','--force','--volumes',cid)


def prepare(app_name,project,expected_image,output_root):
    require(bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',app_name)),'Invalid app selector')
    require(bool(re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,62}',project)),'Invalid project selector')
    require(bool(re.fullmatch(r'sha256:[a-f0-9]{64}',expected_image)),'Invalid approved image ID')
    app=inspect(app_name);app_id=identity(app,project,'leafreef')
    require(app.get('Image')==expected_image,'Application image changed since the reviewed inventory')
    require(app.get('State',{}).get('Health',{}).get('Status')=='healthy','Application is not healthy')
    app_env=environment(app)
    require(app_env.get('LEAFREEF_DB_BACKEND')=='postgres-manual','Expected manual PostgreSQL runtime')
    require(app_env.get('LEAFREEF_ALLOW_LIVE_PAYMENTS','0')!='1' and not app_env.get('MOYASAR_SECRET_KEY') and
            app_env.get('LEAFREEF_WHATSAPP_NOTIFY_ENABLED','0')!='1','Payment/notification gates changed')
    schema=app_env.get('LEAFREEF_PG_SCHEMA','leafreef_import');table_name(schema,'orders')
    media=app_env.get('LEAFREEF_MEDIA','/srv/app/data/media')
    require(media.startswith('/srv/app/data/') and '..' not in Path(media).parts,'Unexpected media directory')
    pg_ids=call('ps','--filter','label=com.docker.compose.project='+project,
        '--filter','label=com.docker.compose.service=postgres','--format={{.ID}}').decode().splitlines()
    require(len(pg_ids)==1 and bool(re.fullmatch(r'[a-f0-9]{12,64}',pg_ids[0])),'Ambiguous PostgreSQL service')
    pg=inspect(pg_ids[0]);pg_id=identity(pg,project,'postgres');pg_env=environment(pg)
    user=pg_env.get('POSTGRES_USER','postgres');database=pg_env.get('POSTGRES_DB',user)
    require(all(re.fullmatch(r'[a-z_][a-z0-9_]{0,62}',v) for v in (user,database)),'Unsupported local PostgreSQL scope')
    url=urlsplit(app_env.get('LEAFREEF_DATABASE_URL',''))
    require(unquote(url.path.lstrip('/'))==database,'App and PostgreSQL database identities differ')
    app_networks=app.get('NetworkSettings',{}).get('Networks',{})
    pg_networks=pg.get('NetworkSettings',{}).get('Networks',{})
    require(any(app_networks[name].get('NetworkID')==pg_networks[name].get('NetworkID') and
                url.hostname in (pg_networks[name].get('Aliases') or [])
                for name in app_networks.keys() & pg_networks.keys()),
            'Application DSN does not identify the scoped PostgreSQL container')
    root=Path(output_root).absolute()
    require(not root.is_symlink(),'Backup parent may not be a symlink')
    root.mkdir(parents=True,exist_ok=True)
    require(shutil.disk_usage(root).free>=512*1024*1024,'Insufficient free space for a private backup')
    destination=Path(tempfile.mkdtemp(prefix='leafreef-verified-backup-',dir=root));destination.chmod(0o700)
    (destination/'INCOMPLETE').touch(mode=0o600)
    private_json(destination/'app-inspect.private.json',app)
    private_json(destination/'postgres-inspect.private.json',pg)
    dump=destination/'database.dump'
    expected=dump_snapshot(pg_id,user,database,schema,dump)
    dump.chmod(0o600)
    require(dump.stat().st_size<=64*1024*1024,'Archive exceeds this small-store rehearsal memory budget')
    private_json(destination/'snapshot.private.json',expected)
    call('cp',app_id+':'+media,str(destination/'media'))
    for path in (destination/'media').iterdir():
        require(not path.is_symlink() and path.is_file() and bool(re.fullmatch(r'[a-f0-9]{32}\.webp',path.name)),
            'Unsafe or unexpected uploaded-media file')
        path.chmod(0o600)
    for reference in expected['media']:
        require(bool(re.fullmatch(r'/media/[a-f0-9]{32}\.webp',reference)) and
            (destination/'media'/reference.split('/')[-1]).is_file(),'Snapshot references a missing uploaded image')
    names=[reference.split('/')[-1] for reference in expected['media']]
    source_hashes=json.loads(call('exec',app_id,'python','-B','-c',IMAGE_PROBE,media,json.dumps(names)))
    require(source_hashes=={name:file_hash(destination/'media'/name) for name in names},
        'Copied uploaded-image bytes differ from the live immutable files')
    dump_digest=file_hash(dump)
    restored=restore_rehearsal(pg['Image'],dump,schema,expected,project)
    require(file_hash(dump)==dump_digest,'Archive changed during restore rehearsal')
    current=inspect(app_name)
    require(current['Id']==app_id and current['Image']==expected_image and current['State']['Running'] is True,
        'Application identity changed during preparation')
    manifest={}
    for path in destination.rglob('*'):
        if path.is_file() and path.name!='INCOMPLETE':
            manifest[str(path.relative_to(destination))]={'bytes':path.stat().st_size,
                'sha256':file_hash(path)}
    report={'status':'PASS','backup_directory':str(destination),
            'created_utc':datetime.now(timezone.utc).isoformat(),
            'snapshot_counts':{name:value['rows'] for name,value in expected['tables'].items()},
            'media_references_verified':len(expected['media']),'restore':restored,
            'deployed':False,'notifications_activated':False,'production_database_restored':False}
    private_json(destination/'backup-manifest.json',manifest)
    private_json(destination/'VERIFIED.json',report)
    (destination/'INCOMPLETE').unlink()
    return report


def file_hash(path):
    digest=hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda:source.read(1024*1024),b''):digest.update(chunk)
    return digest.hexdigest()


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app',default='leafreef-postgres-preview-leafreef-1')
    parser.add_argument('--project',default='leafreef-postgres-preview')
    parser.add_argument('--expected-image',required=True,help='Exact independently verified sha256:... of the currently running application image')
    parser.add_argument('--output-root',default='/home/aidev/leafreef-releases')
    args=parser.parse_args()
    try:report=prepare(args.app,args.project,args.expected_image,args.output_root)
    except BackupError as error:
        report={'status':'FAIL','reason':str(error),'deployed':False,'production_database_restored':False}
    except Exception:
        report={'status':'FAIL','reason':'Backup/rehearsal failed; private diagnostics withheld. Incomplete files are retained.',
                'deployed':False,'production_database_restored':False}
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['status']=='PASS' else 1


if __name__=='__main__':raise SystemExit(main())
