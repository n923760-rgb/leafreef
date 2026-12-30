"""Actual isolated Compose stack acceptance; opt-in CI only, synthetic data."""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import time
import uuid

import httpx
import pytest

from app import main as m
from scripts.export_postgres import export_postgres
from scripts.postgres_runtime_role import runtime_sql
from test_checkout import AUTH, client, order


@pytest.mark.skipif(os.environ.get('LEAFREEF_CONTAINER_TEST') != '1',
                    reason='Requires an explicitly enabled disposable Docker Compose runner')
def test_closed_postgres_compose_stack(client, tmp_path):
    project = 'leafreef-pg-ci-' + uuid.uuid4().hex
    schema = 'leafreef_qa_' + uuid.uuid4().hex
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    base = f'http://127.0.0.1:{port}'
    public_origin = f'http://localhost:{port}'
    envfile = tmp_path / 'preview.env'
    password = secrets.token_hex(32)
    app_password = secrets.token_hex(32)
    fd = os.open(envfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as output:
        output.write(f'POSTGRES_PASSWORD={password}\nPOSTGRES_APP_PASSWORD={app_password}\nADMIN_PASSWORD={AUTH[1]}\n'
                     f'LEAFREEF_PG_SCHEMA={schema}\nLEAFREEF_PG_HTTP_PORT={port}\nPUBLIC_URL={public_origin}\n'
                     'LEAFREEF_PG_IMAGE=leafreef-postgres-preview:ci\n')
    # No ambient project variables or .env from another stack are used.
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(('COMPOSE_', 'LEAFREEF_', 'POSTGRES_', 'ADMIN_', 'PUBLIC_URL', 'MOYASAR_'))}
    pg_image = os.environ.get(
        'LEAFREEF_PG_TEST_POSTGRES_IMAGE',
        'postgres:17@sha256:e711be2c7ff64c9eb8883fc87571621be6caa2f943d825a49e5d20ac5b0221d7'
    )
    env['LEAFREEF_PG_TEST_POSTGRES_IMAGE'] = pg_image
    command = ['docker', 'compose', '--env-file', str(envfile), '-p', project,
               '-f', str(Path(__file__).resolve().parents[1] / 'compose.postgres.preview.yaml')]

    def run(*args, data=None, check=True):
        result = subprocess.run(command + list(args), input=data, capture_output=True,
                                env=env, timeout=120)
        if check:
            assert result.returncode == 0, 'Disposable Compose operation failed; private diagnostics withheld'
        return result

    model = json.loads(run('config', '--format', 'json').stdout)
    assert model['services']['postgres']['image'] == pg_image
    app = model['services']['leafreef']
    assert app['environment']['PUBLIC_URL'] == public_origin
    assert app['environment']['LEAFREEF_ALLOW_CHECKOUT'] == '0'
    assert app['environment']['LEAFREEF_ALLOW_LIVE_PAYMENTS'] == '0'
    assert not app['environment']['MOYASAR_SECRET_KEY']
    assert app['ports'][0]['host_ip'] == '127.0.0.1'
    assert not model['services']['postgres'].get('ports')
    assert app['read_only'] is True and 'ALL' in app['cap_drop']
    for kind in ('container', 'network', 'volume'):
        listed = subprocess.run(['docker', kind, 'ls', '-q', '--filter',
                                 'label=com.docker.compose.project=' + project],
                                capture_output=True, env=env, timeout=15, check=True)
        assert not listed.stdout.strip(), 'Disposable project identity already exists'
    sql = tmp_path / 'seed.sql'
    before = m.DB_PATH.read_bytes()
    export_postgres(m.DB_PATH, sql, schema)
    settings = {'shop_active': False, 'whatsapp_active': False, 'bank_active': False,
                'moyasar_active': False, 'minimum_halalas': 7300}
    with httpx.Client(base_url=base, timeout=10, trust_env=False, headers={'Origin': base}) as api:
        def ready():
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                try:
                    response = api.get('/api/catalog')
                    if response.status_code == 200:
                        return response.json()
                except httpx.RequestError:
                    pass
                time.sleep(.5)
            pytest.fail('PostgreSQL preview API did not become ready')

        try:
            run('up', '-d', 'postgres')
            # The explicit import precedes app startup; the app never seeds PostgreSQL.
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                status = run('exec', '-T', 'postgres', 'pg_isready', '-h', '127.0.0.1', '-U', 'leafreef_preview',
                             '-d', 'leafreef_preview', check=False)
                if status.returncode == 0:
                    break
                time.sleep(.5)
            else:
                pytest.fail('Disposable PostgreSQL did not become ready')
            run('exec', '-T', 'postgres', 'psql', '-U', 'leafreef_preview', '-d', 'leafreef_preview',
                '--set=ON_ERROR_STOP=1', data=sql.read_bytes())
            run('exec', '-T', 'postgres', 'psql', '-U', 'leafreef_preview', '-d', 'leafreef_preview',
                '--set=ON_ERROR_STOP=1', data=runtime_sql(schema, app_password).encode())
            # Exercise forbidden operations in transactions which always roll back on disconnect.
            for forbidden in [f'CREATE TABLE {schema}.forbidden(id int)',
                              f'ALTER TABLE {schema}.products ADD COLUMN forbidden int',
                              f'TRUNCATE {schema}.products CASCADE',
                              f'DELETE FROM {schema}.audit_log',
                              f'UPDATE {schema}.order_events SET note=note',
                              'SET ROLE leafreef_preview', 'CREATE SCHEMA forbidden']:
                denied = run('exec', '-T', '-e', 'PGPASSWORD=' + app_password, 'postgres', 'psql', '-h', '127.0.0.1', '-U', 'leafreef_app', '-d', 'leafreef_preview',
                             '--set=ON_ERROR_STOP=1', data=('BEGIN; ' + forbidden + '; ROLLBACK;').encode(), check=False)
                assert denied.returncode != 0 and (b'permission denied' in denied.stderr or b'must be owner' in denied.stderr)
            run('up', '-d', '--no-build', 'leafreef')
            catalog = ready()
            assert catalog['shop_active'] is False and catalog['products'] == []
            assert len(api.get('/api/admin/data', auth=AUTH).json()['products']) == 34
            pid = 'BAS-ONI-150'
            assert api.put('/api/admin/products/' + pid, auth=AUTH, json={'price_halalas':550, 'enabled':True}).status_code == 200
            assert [p['id'] for p in ready()['products']] == [pid]
            category_url='/api/admin/categories/basics'
            assert api.put(category_url,auth=AUTH,json={'name':'أساسيات اختبار الحاوية','sort':0,'enabled':True}).status_code==200
            assert api.put(category_url+'/visibility',auth=AUTH,json={'enabled':False}).status_code==200
            assert ready()['products']==[]
            assert api.put(category_url+'/visibility',auth=AUTH,json={'enabled':True}).status_code==200
            assert api.post(category_url+'/archive',auth=AUTH).status_code==200
            assert ready()['products']==[]
            assert api.post(category_url+'/restore',auth=AUTH).status_code==200
            assert ready()['products']==[]
            assert api.put(category_url+'/visibility',auth=AUTH,json={'enabled':True}).status_code==200
            assert [p['id'] for p in ready()['products']]==[pid]

            # Real runtime role must persist tracked -> untracked stock without opening checkout.
            current = next(p for p in api.get('/api/admin/data', auth=AUTH).json()['products'] if p['id'] == pid)
            options = current['options']
            options['stock'] = 7
            assert api.put('/api/admin/products/' + pid, auth=AUTH, json={'options':options}).status_code == 200
            current = next(p for p in api.get('/api/admin/data', auth=AUTH).json()['products'] if p['id'] == pid)
            assert current['options']['stock'] == 7
            options = current['options']
            options['stock'] = None
            assert api.put('/api/admin/products/' + pid, auth=AUTH, json={'options':options}).status_code == 200
            run('restart', 'leafreef')
            assert next(p for p in ready()['products'] if p['id'] == pid)['options']['stock'] is None
            assert api.put('/api/admin/products/' + pid, auth=AUTH, json={'enabled':False}).status_code == 200
            assert ready()['products'] == []
            # Both the actual httpx request authority and the configured browser
            # authority use the dynamically chosen published port.
            assert api.put('/api/admin/config', auth=AUTH, json=settings,
                           headers={'Origin': public_origin}).status_code == 200
            wrong_origin = api.put('/api/admin/config', auth=AUTH, json=settings,
                                   headers={'Origin': 'https://unrelated.example.test'})
            assert wrong_origin.status_code == 403
            assert 'X-Leafreef-CSRF-Error' not in wrong_origin.headers
            assert api.get('/api/admin/notifications/whatsapp', auth=AUTH).json()['enabled'] is False

            assert api.get('/api/admin/data').status_code == 401
            assert api.get('/api/admin/data', auth=AUTH).status_code == 200
            assert api.put('/api/admin/config', auth=AUTH, json=settings).status_code == 200
            assert api.put('/api/admin/config', auth=AUTH, json={**settings, 'shop_active': True}).status_code == 409
            assert api.post('/api/checkout', json=order('missing')).status_code == 409
            run('restart', 'leafreef')
            assert ready()['minimum_halalas'] == 7300
            container = run('ps', '-q', 'leafreef').stdout.decode().strip()
            state = json.loads(subprocess.run(['docker', 'inspect', container], capture_output=True,
                                             env=env, timeout=15, check=True).stdout)[0]
            assert state['Config']['User'] == 'leafreef'
            assert state['Config']['Cmd'][-2:] == ['--workers', '1']
            assert state['HostConfig']['ReadonlyRootfs'] is True
            assert state['HostConfig']['Memory'] == 320 * 1024 * 1024
            run('stop', 'postgres')
            response = api.get('/api/catalog')
            assert response.status_code >= 500  # No SQLite fallback when PostgreSQL disappears.
            run('start', 'postgres')
            assert ready()['minimum_halalas'] == 7300
            assert api.post('/api/checkout', json=order('missing')).status_code == 409
            # Qualify the explicit manual runtime with the same limited application role.
            command.extend(['-f', str(Path(__file__).resolve().parents[1] / 'compose.postgres.manual.yaml')])
            env['LEAFREEF_ALLOW_MANUAL_ORDERS'] = '1'
            run('up', '-d', '--no-build', '--no-deps', 'leafreef')
            assert ready()['shop_active'] is False
            # Description + policies complete the launch content the
            # shop-opening gate requires (seed product carries an image).
            assert api.put('/api/admin/products/' + pid, auth=AUTH, json={'price_halalas':550,'enabled':True,'description':'بصل مقطع جاهز للطبخ'}).status_code == 200
            zone = api.post('/api/admin/cities', auth=AUTH, json={'city':'أبها','fee_halalas':1000,'enabled':True})
            assert zone.status_code == 200
            manual = {**settings, 'shop_active':True,'whatsapp_active':True,'whatsapp':'966500000000','minimum_halalas':0,
                      'storefront_delivery_policy':'التوصيل في الموعد المختار',
                      'storefront_returns_policy':'الاسترجاع خلال يوم من الاستلام',
                      'storefront_privacy_policy':'خصوصية بيانات العميل محفوظة',
                      'storefront_terms':'شروط الشراء المعتمدة'}
            assert api.put('/api/admin/config',auth=AUTH,json=manual).status_code == 200
            body = {**order(zone.json()['id'],'whatsapp'), 'address':'', 'request_key':'4'*32,'location_url':'https://maps.app.goo.gl/synthetic'}
            first = api.post('/api/checkout',json=body)
            assert first.status_code == 200, 'Manual runtime checkout failed'
            saved = first.json()
            stored=next(o for o in api.get('/api/admin/data',auth=AUTH).json()['orders'] if o['id']==saved['id'])
            assert stored['shipping']==1000 and 'maps.app.goo.gl/synthetic' in stored['notes']
            assert stored['city']=='أبها'
            assert saved['payment_status'] == 'awaiting_confirmation' and not saved['payment_url']
            assert api.post('/api/checkout',json=body).json()['id'] == saved['id']
            assert api.post('/api/checkout',json={**body,'method':'moyasar','address':'عنوان اختبار للدفع الإلكتروني','request_key':'5'*32}).status_code == 409
            assert api.put('/api/admin/config',auth=AUTH,json={**manual,'moyasar_active':True}).status_code == 409
            run('restart','leafreef')
            assert ready()['shop_active'] is True
            tracking = api.get('/api/orders/'+saved['id'],params={'token':saved['token']}).json()
            assert saved['id'] in tracking['whatsapp_url'] and tracking['status']=='awaiting_confirmation'
            complete='/api/admin/orders/'+saved['id']+'/complete-manual'
            for _ in range(2): assert api.post(complete,auth=AUTH).status_code==200
            closed=api.get('/api/orders/'+saved['id'],params={'token':saved['token']}).json()
            assert closed['fulfilment']=='delivered' and closed['status']=='awaiting_confirmation'
            # Rehearse image-only recreation and reversal on this disposable
            # project, preserving the manual order and the exact DB container.
            from deploy import rollout
            current_image = rollout.inspect_one(command, env, 'leafreef')['Image']
            rehearsal_tag = project + ':rollout'
            build = subprocess.run(
                ['docker', 'build', '--pull=false', '--network', 'none', '-t', rehearsal_tag, '-'],
                input=b'FROM leafreef-postgres-preview:ci\nLABEL site.leafreef.rollout-rehearsal="1"\n',
                env=env, capture_output=True, timeout=120)
            assert build.returncode == 0, 'Disposable rehearsal image build failed'
            try:
                target_image = rollout.image_id(command, env, rehearsal_tag)
                assert target_image != current_image
                # HTTP readiness after restart precedes Docker's periodic health probe.
                # Wait for both real health checks; never bypass rollout preflight.
                deadline = time.monotonic() + 90
                while time.monotonic() < deadline:
                    if all(rollout.healthy(rollout.inspect_one(command, env, service))
                           for service in ('leafreef', 'postgres')):
                        break
                    time.sleep(1)
                else:
                    pytest.fail('Disposable services did not reach Docker healthy status')
                model, app_before, db_before = rollout.capture_baseline(command, env, project, current_image)
                candidate = rollout.override_command(command, env, model, rehearsal_tag, tmp_path/'rollout.json')
                switched = rollout.switch_image(command, candidate, env, project, current_image,
                                                target_image, model, app_before, db_before)
                assert switched['Image'] == target_image
                assert api.get('/api/orders/'+saved['id'],params={'token':saved['token']}).json()['fulfilment'] == 'delivered'
                model2, app2, db2 = rollout.capture_baseline(candidate, env, project, target_image)
                returned = rollout.switch_image(candidate, command, env, project, target_image,
                                                current_image, model2, app2, db2)
                assert returned['Image'] == current_image
                assert rollout.database_signature(rollout.inspect_one(command, env, 'postgres')) == rollout.database_signature(db_before)
                assert api.get('/api/orders/'+saved['id'],params={'token':saved['token']}).json()['fulfilment'] == 'delivered'
            finally:
                # This unique synthetic tag is never a production or CI app tag.
                subprocess.run(['docker', 'image', 'rm', rehearsal_tag], env=env,
                               capture_output=True, timeout=30)
            env['LEAFREEF_ALLOW_MANUAL_ORDERS']='0'
            run('up','-d','--no-build','--no-deps','leafreef')
            assert ready()['shop_active'] is False
            # Replay resolves before the shop gate so the customer recovers
            # the already-created order; a fresh attempt stays blocked.
            replay = api.post('/api/checkout',json=body)
            assert replay.status_code == 200 and replay.json()['id'] == saved['id']
            assert api.post('/api/checkout',json={**body,'request_key':'6'*32}).status_code == 409
        finally:
            run('down', '--volumes', '--remove-orphans')
    assert m.DB_PATH.read_bytes() == before

