import pytest
from native_postgres_harness import native_database, validate_test_url


@pytest.mark.parametrize('url',[
    'postgresql://qa@127.0.0.1/leafreef_test_orders',
    'postgres://qa@localhost:55432/leafreef_test_qa?sslmode=disable',
    'postgresql://qa@[::1]/leafreef_test_unit?sslmode=require',
])
def test_native_url_accepts_only_explicit_disposable_database(url):
    assert validate_test_url(url).startswith('leafreef_test_')


@pytest.mark.parametrize('url',[
    'postgresql://qa@db.example/leafreef_test_qa',
    'postgresql://qa@localhost/production',
    'postgresql://qa@localhost/postgres',
    'postgresql://qa@localhost/leafreef_test_qa?host=remote',
    'postgresql://qa@localhost/leafreef_test_qa?options=-csearch_path=public',
    'postgresql://qa@localhost/leafreef_test_qa#secret',
    'postgresql://localhost/leafreef_test_qa',
    'postgresql://qa@localhost:0/leafreef_test_qa',
    'postgresql://qa@localhost/leafreef_test_qa?sslmode=disable&sslmode=require',
    'postgresql://qa@localhost/%6ceafreef_test_qa',
    'postgresql://qa@local\nhost/leafreef_test_qa',
])
def test_native_url_rejects_other_projects_and_connection_overrides(url):
    with pytest.raises(ValueError):validate_test_url(url)


class Result:
    def __init__(self,row=None):self.row=row
    def fetchone(self):return self.row


class Control:
    def __init__(self,psycopg,existing=False,fail_import=False):
        self.psycopg=psycopg;self.existing=existing;self.fail_import=fail_import;self.queries=[]
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def execute(self,query,parameters=None):
        query=query if isinstance(query,str) else query.as_string()
        self.queries.append(query)
        if query=='SELECT current_database()':return Result(('leafreef_test_unit',))
        if query=='SELECT version()':return Result(('PostgreSQL standalone fixture',))
        if query.startswith('SELECT 1 FROM pg_namespace'):return Result((1,) if self.existing else None)
        if query.startswith('BEGIN') and self.fail_import:raise self.psycopg.IntegrityError('synthetic import failure')
        return Result()


@pytest.mark.parametrize('existing,fail_import,body_failure',[(True,False,False),(False,True,False),(False,False,False),(False,False,True)])
def test_cleanup_is_limited_to_a_successfully_created_schema(tmp_path,monkeypatch,existing,fail_import,body_failure):
    psycopg=pytest.importorskip('psycopg')
    control=Control(psycopg,existing,fail_import)
    monkeypatch.setattr(psycopg,'connect',lambda *a,**kw:control)
    monkeypatch.setenv('LEAFREEF_NATIVE_PG_TEST_URL','postgresql://qa@localhost/leafreef_test_unit')
    schema='leafreef_qa_'+'a'*32
    sql=tmp_path/'source.sql';sql.write_text('BEGIN; COMMIT;')
    def run():
        with native_database(sql,schema):
            if body_failure:raise ValueError('synthetic body failure')
    if existing:
        with pytest.raises(RuntimeError,match='already exists'):run()
    elif fail_import:
        with pytest.raises(psycopg.IntegrityError):run()
    elif body_failure:
        with pytest.raises(ValueError,match='body failure'):run()
    else:run()
    drops=[q for q in control.queries if q.startswith('DROP SCHEMA')]
    assert drops==([] if existing or fail_import else ['DROP SCHEMA "'+schema+'" CASCADE'])
    if fail_import or not existing:assert 'ROLLBACK' in control.queries


def test_native_harness_never_reuses_public_schema(tmp_path):
    with pytest.raises(ValueError):
        with native_database(tmp_path/'source.sql','public'):pass


def test_explicit_native_run_without_url_fails_instead_of_skipping(tmp_path,monkeypatch):
    monkeypatch.delenv('LEAFREEF_NATIVE_PG_TEST_URL',raising=False)
    with pytest.raises(RuntimeError,match='requires LEAFREEF_NATIVE_PG_TEST_URL'):
        with native_database(tmp_path/'source.sql','leafreef_qa_'+'a'*32):pass
