import json
import hashlib
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
import uuid

import pytest

from scripts import prepare_release_backup as b
from app import main as m
from scripts.export_postgres import export_postgres
from scripts.postgres_runtime_role import runtime_sql
from test_checkout import client, AUTH
from test_postgres_orders import pg_client, sqlite_client


def test_summary_covers_every_table_and_is_readonly(pg_client):
    import psycopg
    with psycopg.connect(m.DATABASE_URL) as conn:
        conn.read_only=True
        conn.execute("SELECT set_config('search_path',%s,true)",('"'+m.PG_SCHEMA+'",pg_catalog',))
        before={name:conn.execute('SELECT COUNT(*) FROM '+name).fetchone()[0] for name in b.TABLES}
        row=conn.execute(b.summary_sql(m.PG_SCHEMA)).fetchone()
        result=row[0]
        assert result['readonly'] and result['server_major']==conn.info.server_version//10000
        assert set(result['tables'])==set(b.TABLES)
        assert {name:value['rows'] for name,value in result['tables'].items()}==before
        assert all(len(value['sha256'])==64 for value in result['tables'].values())
        assert result['sequences_ready']


@pytest.mark.parametrize('value',['public','leafreef_x;DROP SCHEMA x','../leafreef_x','leafreef_X'])
def test_scope_rejected_before_any_sql(value):
    with pytest.raises(b.BackupError):b.summary_sql(value)


def test_wrong_image_never_creates_backup_or_executes(monkeypatch,tmp_path):
    app={'Id':'b'*64,'Image':'sha256:'+'c'*64,'Config':{'Labels':{
        'com.docker.compose.project':'leafreef_test','com.docker.compose.service':'leafreef'}},'State':{'Running':True}}
    monkeypatch.setattr(b,'inspect',lambda _:app)
    monkeypatch.setattr(b,'call',lambda *a,**kw:pytest.fail('must not execute Docker commands'))
    destination=tmp_path/'not-created'
    with pytest.raises(b.BackupError):b.prepare('app','leafreef_test','sha256:'+'a'*64,destination)
    assert not destination.exists()


def test_cleanup_refuses_unowned_container(monkeypatch,tmp_path):
    calls=[]
    def call(*args,**kwargs):
        calls.append(args)
        if args[0]=='run':return ('b'*64).encode()
        raise b.BackupError('synthetic startup failure')
    monkeypatch.setattr(b,'call',call)
    monkeypatch.setattr(b,'inspect',lambda _: {'Config':{'Labels':{}}})
    monkeypatch.setattr(b.time,'monotonic',lambda:100)
    def wait(*args):raise b.BackupError('synthetic startup failure')
    monkeypatch.setattr(b.time,'sleep',wait)
    with pytest.raises(b.BackupError,match='cleanup scope mismatch'):
        b.restore_rehearsal('sha256:'+'a'*64,tmp_path/'dump','leafreef_test',{},'leafreef_test')
    assert not any(args[0]=='rm' for args in calls)


def test_image_fingerprint_checks_copied_bytes_and_rejects_symlinks(tmp_path):
    name='a'*32+'.webp';image=tmp_path/name;image.write_bytes(b'synthetic-image-bytes')
    def run():
        return subprocess.run([sys.executable,'-B','-c',b.IMAGE_PROBE,str(tmp_path),json.dumps([name])],capture_output=True,text=True)
    result=run();assert result.returncode==0
    assert json.loads(result.stdout)=={name:hashlib.sha256(b'synthetic-image-bytes').hexdigest()}
    image.unlink();image.symlink_to(tmp_path/'not-a-real-photo')
    assert run().returncode!=0


@pytest.mark.skipif(os.getenv('LEAFREEF_BACKUP_CONTAINER_TEST')!='1',reason='Requires explicitly enabled disposable Docker runner')
def test_online_backup_and_isolated_restore(client,tmp_path,monkeypatch):
    project='leafreef-backup-ci-'+uuid.uuid4().hex[:16]
    schema='leafreef_qa_'+uuid.uuid4().hex
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    envfile=tmp_path/'private.env'
    password=secrets.token_hex(32);app_password=secrets.token_hex(32)
    envfile.write_text('POSTGRES_PASSWORD='+password+'\nPOSTGRES_APP_PASSWORD='+app_password+
        '\nADMIN_PASSWORD='+AUTH[1]+'\nLEAFREEF_PG_SCHEMA='+schema+'\nLEAFREEF_PG_HTTP_PORT='+str(port)+
        '\nLEAFREEF_PG_IMAGE=leafreef-postgres-preview:ci\n')
    envfile.chmod(0o600)
    network=tmp_path/'network.json';network.write_text(json.dumps({'networks':{'default':{'internal':True}}}))
    root=Path(__file__).resolve().parents[1]
    command=['docker','compose','--env-file',str(envfile),'-p',project,'-f',str(root/'compose.postgres.preview.yaml'),
             '-f',str(root/'compose.postgres.manual.yaml'),'-f',str(network)]
    env={k:v for k,v in os.environ.items() if not k.startswith(('COMPOSE_','LEAFREEF_','POSTGRES_','ADMIN_','PUBLIC_URL','MOYASAR_'))}
    pg_image = os.environ.get(
        'LEAFREEF_PG_TEST_POSTGRES_IMAGE', 'postgres:17@sha256:e711be2c7ff64c9eb8883fc87571621be6caa2f943d825a49e5d20ac5b0221d7'
    )
    env['LEAFREEF_PG_TEST_POSTGRES_IMAGE'] = pg_image
    def compose(*args,data=None):
        result=subprocess.run(command+list(args),input=data,capture_output=True,env=env,timeout=120)
        assert result.returncode==0,'Disposable Compose operation failed; private diagnostics withheld'
        return result.stdout
    model = json.loads(compose('config', '--format', 'json'))
    assert model['services']['postgres']['image'] == pg_image
    try:
        compose('up','-d','--no-build','postgres')
        pgid=compose('ps','-q','postgres').decode().strip()
        deadline=time.monotonic()+60
        while True:
            try:b.call('exec',pgid,'pg_isready','-h','127.0.0.1','-U','leafreef_preview','-d','leafreef_preview',timeout=5);break
            except b.BackupError:
                assert time.monotonic()<deadline
                time.sleep(.5)
        filename='d'*32+'.webp'
        with m.db() as conn:
            conn.execute('UPDATE products SET image=? WHERE id=?',('/media/'+filename,'BAS-ONI-150'))
        sql=tmp_path/'source.sql';export_postgres(m.DB_PATH,sql,schema)
        compose('exec','-T','postgres','psql','-U','leafreef_preview','-d','leafreef_preview','--set=ON_ERROR_STOP=1',data=sql.read_bytes())
        compose('exec','-T','postgres','psql','-U','leafreef_preview','-d','leafreef_preview','--set=ON_ERROR_STOP=1',data=runtime_sql(schema,app_password).encode())
        compose('up','-d','--no-build','--no-deps','leafreef')
        appid=compose('ps','-q','leafreef').decode().strip()
        deadline=time.monotonic()+60
        while b.inspect(appid)['State'].get('Health',{}).get('Status')!='healthy':
            assert time.monotonic()<deadline
            time.sleep(.5)
        # Seed synthetic image bytes without publishing the internal test network.
        b.call('exec',appid,'python','-B','-c',
            "from pathlib import Path;from PIL import Image;path=Path('/srv/app/data/media');"
            "path.mkdir(exist_ok=True);Image.new('RGB',(50,50),'green').save(path/'"+filename+"','WEBP')")
        app_before=b.inspect(appid)
        real_call=b.call;inserted=False
        def concurrent_write(*args,**kwargs):
            nonlocal inserted
            if len(args)>3 and args[0]=='exec' and args[3]=='pg_dump' and not inserted:
                inserted=True
                real_call(*b.pg_args(pgid,'leafreef_preview','leafreef_preview'),
                    '--command=INSERT INTO "'+schema+'".config(key,value) VALUES (\'post_snapshot_marker\',\'kept-in-source\')')
            return real_call(*args,**kwargs)
        monkeypatch.setattr(b,'call',concurrent_write)
        report=b.prepare(appid,project,app_before['Image'],tmp_path/'backups')
        assert report['status']=='PASS' and not report['deployed'] and not report['production_database_restored']
        assert report['restore']['tables_verified']==len(b.TABLES) and inserted
        assert b.inspect(appid)['State']['StartedAt']==app_before['State']['StartedAt']
        current=json.loads(real_call(*b.pg_args(pgid,'leafreef_preview','leafreef_preview'),
            '--command=BEGIN READ ONLY; '+b.summary_sql(schema)+' ROLLBACK;'))
        assert current['tables']['config']['rows']==report['snapshot_counts']['config']+1
        assert current['tables']['orders']['rows']==report['snapshot_counts']['orders']
        folder=Path(report['backup_directory'])
        assert (folder/'VERIFIED.json').is_file() and not (folder/'INCOMPLETE').exists()
        assert report['media_references_verified']==1
        assert (folder.stat().st_mode & 0o077)==0
        assert all((p.stat().st_mode & 0o077)==0 for p in folder.rglob('*') if p.is_file())
        dump=folder/'database.dump';broken=tmp_path/'broken.dump';broken.write_bytes(dump.read_bytes()[:20])
        expected=json.loads((folder/'snapshot.private.json').read_text())
        with pytest.raises(b.BackupError):b.restore_rehearsal(b.inspect(pgid)['Image'],broken,schema,expected,project)
        assert b.inspect(appid)['State']['StartedAt']==app_before['State']['StartedAt']
    finally:
        compose('down','--volumes','--remove-orphans')


def test_cli_requires_explicit_approved_image_before_docker():
    from pathlib import Path
    result=subprocess.run([sys.executable,'-B',str(Path(b.__file__).resolve()),'--app','synthetic-app'],
        capture_output=True,text=True,timeout=10)
    assert result.returncode!=0
    assert '--expected-image' in result.stderr
    assert 'PGPASSWORD' not in result.stderr
