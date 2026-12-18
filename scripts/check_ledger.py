"""Run python scripts/check_ledger.py /path/to/offline-copy.sqlite3 on a standalone backup."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path


def check(db):
    balances = dict(db.execute("SELECT wallet_id, balance_minor FROM wallets"))
    totals = dict.fromkeys(balances, 0)
    errors = 0
    for wallet, amount in db.execute("SELECT wallet_id, amount_minor FROM wallet_transactions"):
        if wallet not in balances or type(amount) is not int:
            errors += 1
        else:
            totals[wallet] += amount
    for wallet, balance in balances.items():
        if type(balance) is not int or balance != totals[wallet]:
            errors += 1
    return len(balances), errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("copy", type=Path)
    path = parser.parse_args().copy
    try:
        uri = path.resolve(strict=True).as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            count, errors = check(db)
    except (OSError, sqlite3.Error, ValueError):
        count, errors = 0, 1
    print(f"wallets={count} errors={errors}")
    return int(errors > 0)


if __name__ == "__main__":
    raise SystemExit(main())
