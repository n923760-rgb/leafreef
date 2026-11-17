"""Process one bounded batch. Invoke externally; does not alter server schedules."""
import argparse
import asyncio
import json
from . import main as store
from . import notifications


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit',type=int,default=20)
    args=parser.parse_args()
    try:
        if notifications.enabled():
            store.start_db()
        result=asyncio.run(notifications.process(store.db,limit=args.limit))
    except Exception:
        parser.exit(1,'Notification batch failed; no private diagnostics printed\n')
    print(json.dumps(result))


if __name__=='__main__':main()
