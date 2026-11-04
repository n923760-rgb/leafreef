import pytest
from scripts.postgres_runtime_role import runtime_sql


@pytest.mark.parametrize('schema,password', [('public','a'*64), ('leafreef_x;DROP','a'*64), ('leafreef_x',"'unsafe"), ('leafreef_x','A'*64)])
def test_runtime_sql_rejects_unsafe_input(schema, password):
    with pytest.raises(ValueError):
        runtime_sql(schema, password)


def test_explicit_runtime_permissions():
    sql = runtime_sql('leafreef_preview', 'a'*64)
    assert 'CREATE ROLE leafreef_app' in sql
    assert 'NOSUPERUSER NOCREATEDB NOCREATEROLE' in sql
    assert 'GRANT SELECT, INSERT ON "leafreef_preview"."audit_log"' in sql
    assert 'GRANT SELECT, INSERT ON "leafreef_preview"."order_events"' in sql
    assert 'GRANT SELECT, INSERT, UPDATE ON "leafreef_preview"."products"' in sql
    assert 'GRANT USAGE ON ALL SEQUENCES' in sql
    assert 'GRANT ALL' not in sql and 'GRANT DELETE' not in sql
    assert sql.startswith('BEGIN;') and sql.endswith('COMMIT;\n')
