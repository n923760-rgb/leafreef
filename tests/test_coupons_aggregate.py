#!/usr/bin/env python3
"""pytest-discoverable static + sqlite check: coupons admin uses one aggregate
query (no N+1) and the composite index exists."""
import sys
import re
import sqlite3
from pathlib import Path

COUPONS = Path(__file__).resolve().parent.parent / "app" / "coupons.py"
MAIN = Path(__file__).resolve().parent.parent / "app" / "main.py"


def _checks() -> list[str]:
    fails: list[str] = []
    src = COUPONS.read_text(encoding="utf-8")

    # Static: admin() must use GROUP BY and must not loop used() per item.
    if "GROUP BY current" not in src:
        fails.append("admin() missing aggregate GROUP BY current")
    m = re.search(r"def admin\(conn\):(.*?)(?=\n\ndef )", src, re.S)
    body = m.group(1) if m else ""
    if "used(conn" in body:
        fails.append("admin() still calls used() per item (N+1)")

    # Index present in the idempotent schema block.
    main_src = MAIN.read_text(encoding="utf-8")
    if "idx_order_events_event_current ON order_events(event_type,current)" not in main_src:
        fails.append("index idx_order_events_event_current missing")

    # sqlite: aggregate GROUP BY equals the per-item COUNT queries.
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE order_events(id INTEGER PRIMARY KEY, event_type TEXT, current TEXT)")
    db.executemany(
        "INSERT INTO order_events(event_type,current) VALUES (?,?)",
        [("coupon_applied", "c1"), ("coupon_applied", "c1"), ("coupon_applied", "c2")],
    )
    agg = {
        r[0]: r[1]
        for r in db.execute(
            "SELECT current, COUNT(*) FROM order_events WHERE event_type=? AND current IN ('c1','c2') GROUP BY current",
            ("coupon_applied",),
        )
    }
    expect = {
        cid: db.execute("SELECT COUNT(*) FROM order_events WHERE event_type=? AND current=?", ("coupon_applied", cid)).fetchone()[0]
        for cid in ("c1", "c2")
    }
    if agg != expect:
        fails.append(f"aggregate mismatch {agg} != {expect}")
    db.close()
    return fails


def test_coupons_aggregate_and_composite_index():
    fails = _checks()
    assert not fails, fails


def main() -> int:
    fails = _checks()
    print(f"test_coupons_aggregate: {len(fails)} failures -> {'PASS' if not fails else 'FAIL ' + str(fails)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
