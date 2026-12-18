"""Run python scripts/check_schedule.py /path/to/offline-copy.sqlite3 on a standalone backup."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date
from pathlib import Path


def check(db):
    reasons = Counter()
    count = 0
    revisions = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_log'").fetchone():
        for key, actor, raw in db.execute(
            "SELECT entity_id, actor_id, details FROM audit_log "
            "WHERE entity_type='payment_plan' AND action='payment_plan.interval'"
        ):
            change = json.loads(raw)
            if not isinstance(change, dict) or type(change.get("version")) is not int:
                reasons["audit"] += 1
                continue
            if key not in revisions or change["version"] > revisions[key][1]["version"]:
                revisions[key] = (actor, change)
    orders = db.execute("SELECT order_id, user_id, total_minor FROM orders WHERE status='active'")
    for order, owner, total in orders:
        count += 1
        plans = db.execute(
            "SELECT plan_id, user_id, payments_count, interval_days, first_due_date, status "
            "FROM payment_plans WHERE order_id=?", (order,)
        ).fetchall()
        if len(plans) != 1:
            reasons["plan"] += 1
            continue
        plan, user, size, interval, first, status = plans[0]
        if user != owner or user is None:
            reasons["owner"] += 1
        if (size, interval, status) != (4, 7, "active"):
            reasons["terms"] += 1
        parts = db.execute(
            "SELECT sequence_no, due_date, amount_minor FROM installments "
            "WHERE plan_id=? ORDER BY sequence_no", (plan,)
        ).fetchall()
        if [row[0] for row in parts] != [1, 2, 3, 4]:
            reasons["sequence"] += 1
        try:
            start = date.fromisoformat(first)
            offsets = [(date.fromisoformat(row[1]) - start).days for row in parts]
            valid = offsets == [0, 7, 14, 21]
            if plan in revisions:
                actor, change = revisions[plan]
                step = change.get("interval_days")
                count_changed = change.get("updated_installments")
                gaps = [b - a for a, b in zip(offsets, offsets[1:])]
                valid = (
                    actor == owner and len(offsets) == 4 and offsets[0] == 0
                    and change.get("due_dates") == [row[1] for row in parts]
                    and type(step) is int and 1 <= step <= 365
                    and type(count_changed) is int and 1 <= count_changed <= 4
                    and all(1 <= gap <= 365 for gap in gaps)
                    and all(gap == step for gap in gaps[-count_changed:])
                )
            if not valid:
                reasons["dates"] += 1
        except (ValueError, TypeError):
            reasons["dates"] += 1
        amounts = [row[2] for row in parts]
        if (type(total) is not int or any(type(x) is not int or x <= 0 for x in amounts)
                or sum(amounts) != total):
            reasons["amount"] += 1
    return count, reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("copy", type=Path)
    path = parser.parse_args().copy
    try:
        uri = path.resolve(strict=True).as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            count, reasons = check(db)
    except (OSError, sqlite3.Error, ValueError):
        count, reasons = 0, Counter(database=1)
    print(f"orders={count} errors={reasons.total()}", *(f"{k}={v}" for k, v in sorted(reasons.items())))
    return int(bool(reasons))


if __name__ == "__main__":
    raise SystemExit(main())
