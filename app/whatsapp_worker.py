"""Process one bounded batch. Invoke externally; does not alter server schedules."""
import argparse
import asyncio
import json
from . import main as store
from . import notifications


def check():
    """Read-only local readiness, with no initialization or provider request."""
    if not notifications.enabled():
        return {'enabled':False,'local_ready':False,'reason':'disabled','provider_check':'NOT_RUN'}
    notifications.Settings.load()
    if store.DB_BACKEND=='sqlite' and (not store.DB_PATH.is_file() or store.DB_PATH.is_symlink()):
        raise ValueError('Expected an existing test database')
    with store.db() as conn:
        if store.DB_BACKEND in ('postgres-preview','postgres-manual'):
            store.database.verify_preview_schema(conn,require_closed=store.DB_BACKEND=='postgres-preview')
        for table in ('orders','order_events','config'):
            conn.execute('SELECT * FROM '+table+' LIMIT 0')
        recent=notifications.summary(conn)
    return {'enabled':True,'local_ready':True,'backend':store.DB_BACKEND,
            'recent_notifications':len(recent),'provider_check':'NOT_RUN'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit',type=int,default=20)
    parser.add_argument('--check',action='store_true',help='Read-only local checks; never initializes a database or sends messages')
    args=parser.parse_args()
    try:
        if args.check:
            result=check()
        else:
            if notifications.enabled():
                store.start_db()
            result=asyncio.run(notifications.process(store.db,limit=args.limit))
    except Exception:
        parser.exit(1,'Notification batch failed; no private diagnostics printed\n')
    print(json.dumps(result))


if __name__=='__main__':main()
