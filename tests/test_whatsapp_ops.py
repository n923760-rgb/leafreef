"""Read-only readiness and host identity gates; Docker/provider are never real."""
import json
import os
from pathlib import Path
import subprocess

import pytest

from app import main as m
from app import notifications as n
from app import whatsapp_worker as worker
from test_checkout import client
from test_postgres_orders import pg_client, sqlite_client
from test_notifications import settings


def test_disabled_check_has_no_database_or_provider_access(monkeypatch):
    monkeypatch.setenv('LEAFREEF_WHATSAPP_NOTIFY_ENABLED','0')
    def forbidden(*args,**kwargs):pytest.fail('disabled check must not access DB/provider')
    monkeypatch.setattr(m,'db',forbidden)
    monkeypatch.setattr(n.Settings,'load',forbidden)
    assert worker.check()=={'enabled':False,'local_ready':False,'reason':'disabled','provider_check':'NOT_RUN'}


def test_missing_database_is_not_created(tmp_path,monkeypatch):
    monkeypatch.setattr(m,'DB_BACKEND','sqlite')
    target=tmp_path/'not-created'/'store.db'
    monkeypatch.setattr(m,'DB_PATH',target)
    with pytest.raises(ValueError):worker.check()
    assert not target.parent.exists()


def test_missing_configuration_does_not_open_database(monkeypatch):
    monkeypatch.setenv('WHATSAPP_ACCESS_TOKEN','')
    def forbidden():pytest.fail('invalid settings must not open DB')
    monkeypatch.setattr(m,'db',forbidden)
    with pytest.raises(ValueError):worker.check()


def readonly_check(monkeypatch):
    def forbidden(*args,**kwargs):pytest.fail('readiness must not initialize or send')
    monkeypatch.setattr(m,'start_db',forbidden)
    monkeypatch.setattr(n,'process',forbidden)
    with m.db() as conn:
        before={t:[dict(r) for r in conn.execute('SELECT * FROM '+t)] for t in ('orders','order_events','config','products')}
    result=worker.check()
    assert result['local_ready'] and result['provider_check']=='NOT_RUN'
    with m.db() as conn:
        after={t:[dict(r) for r in conn.execute('SELECT * FROM '+t)] for t in before}
    assert after==before


def test_existing_sqlite_check_is_readonly(client,monkeypatch):readonly_check(monkeypatch)


def test_existing_postgres_check_is_readonly(pg_client,monkeypatch):readonly_check(monkeypatch)


@pytest.fixture
def docker_stub(tmp_path):
    binary=tmp_path/'docker'
    binary.write_text('''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
args=sys.argv[1:]
assert all(key not in os.environ for key in ('DOCKER_HOST','DOCKER_CONTEXT','DOCKER_TLS_VERIFY'))
with Path(os.environ['DOCKER_TEST_LOG']).open('a') as log:log.write(json.dumps(args)+'\\n')
if args[2]=='inspect':print(os.environ['DOCKER_TEST_IDENTITY'])
elif args[2]=='exec':
 if args[-1]=='--check' and os.environ.get('DOCKER_TEST_CHECK_FAIL')=='1':sys.exit(1)
 print('{"synthetic":true}')
else:sys.exit(2)
''')
    binary.chmod(0o700)
    log=tmp_path/'calls.jsonl'
    image='sha256:'+'a'*64
    env={**os.environ,'PATH':str(tmp_path)+os.pathsep+os.environ['PATH'],
         'DOCKER_TEST_LOG':str(log),'DOCKER_TEST_IDENTITY':'b'*64+'|'+image+'|leafreef_test|true',
         'LEAFREEF_NOTIFY_CONTAINER':'leafreef-test','LEAFREEF_NOTIFY_IMAGE_ID':image,
         'LEAFREEF_NOTIFY_COMPOSE_PROJECT':'leafreef_test','DOCKER_HOST':'tcp://must-not-use.invalid:2375',
         'DOCKER_CONTEXT':'must-not-use','DOCKER_TLS_VERIFY':'1'}
    return env,log


def invoke(env,mode):
    return subprocess.run(['bash',str(Path(__file__).resolve().parents[1]/'scripts/run_whatsapp_worker.sh'),mode],env=env,capture_output=True,text=True)


@pytest.mark.parametrize('mode,expected_execs',[('--check',1),('--run',2)])
def test_host_gate_pins_socket_and_immutable_container(docker_stub,mode,expected_execs):
    env,log=docker_stub
    result=invoke(env,mode);assert result.returncode==0,result.stderr
    calls=[json.loads(line) for line in log.read_text().splitlines()]
    assert len(calls)==expected_execs+1
    assert all(c[:2]==['--host','unix:///var/run/docker.sock'] for c in calls)
    assert all(c[3]=='b'*64 for c in calls[1:])
    assert calls[1][-1]=='--check'
    if mode=='--run':assert calls[2][-2:]==['--limit','20']


@pytest.mark.parametrize('identity',[
    'b'*64+'|sha256:'+'c'*64+'|leafreef_test|true',
    'b'*64+'|sha256:'+'a'*64+'|another_project|true',
    'b'*64+'|sha256:'+'a'*64+'|leafreef_test|false',
    'untrusted-id|sha256:'+'a'*64+'|leafreef_test|true',
])
def test_wrong_target_never_executes(docker_stub,identity):
    env,log=docker_stub;env['DOCKER_TEST_IDENTITY']=identity
    assert invoke(env,'--run').returncode!=0
    calls=[json.loads(line) for line in log.read_text().splitlines()]
    assert len(calls)==1 and calls[0][2]=='inspect'


def test_failed_readiness_never_runs_batch(docker_stub):
    env,log=docker_stub;env['DOCKER_TEST_CHECK_FAIL']='1'
    assert invoke(env,'--run').returncode!=0
    calls=[json.loads(line) for line in log.read_text().splitlines()]
    assert len(calls)==2 and calls[-1][-1]=='--check'


def test_unconfigured_host_never_touches_docker(docker_stub):
    env,log=docker_stub;env['LEAFREEF_NOTIFY_IMAGE_ID']=''
    assert invoke(env,'--run').returncode!=0
    assert not log.exists()
