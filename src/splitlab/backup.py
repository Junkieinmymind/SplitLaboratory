"""Online SQLite snapshots and offline restore to a fresh path."""

import argparse
import hashlib
import os
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path

TABLES = frozenset("""
demo_events users demo_profiles products underwriting_applications underwriting_decisions
orders payment_plans installments wallets wallet_transactions payments reminders
application_replays audit_log telegram_links telegram_launches
""".split())


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _validate(path: Path) -> None:
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if not TABLES <= tables:
            raise ValueError("Missing SplitLab tables")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite integrity check failed")
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Broken foreign keys")


def _check_path(path: Path) -> None:
    if any(os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("Expected a standalone file without SQLite sidecars")


def _publish(source: Path, target: Path, *, checksum: str | None) -> str:
    source = source.expanduser().resolve(strict=True)
    target = target.expanduser().absolute()
    if not source.is_file() or target.suffix != ".sqlite3":
        raise ValueError("Expected a file source and a new .sqlite3 destination")
    if os.path.lexists(target):
        raise FileExistsError(target)
    _check_path(target)
    target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        stage = Path(folder) / "snapshot.sqlite3"
        stage.touch(mode=0o600)
        if checksum is None:
            with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as db:
                with closing(sqlite3.connect(stage)) as dest:
                    deadline = time.monotonic() + 120

                    def check_time(status, remaining, total):
                        if status != sqlite3.SQLITE_DONE and time.monotonic() > deadline:
                            raise TimeoutError("Snapshot timed out")

                    db.backup(dest, pages=256, progress=check_time)
                    dest.execute("PRAGMA journal_mode=DELETE")
        else:
            _check_path(source)
            shutil.copyfile(source, stage)
        _check_path(stage)
        digest = _digest(stage)
        if checksum is not None and checksum.lower() != digest:
            raise ValueError("SHA-256 mismatch")
        _validate(stage)
        with stage.open("rb+") as stream:
            os.fsync(stream.fileno())
        _check_path(target)
        os.link(stage, target)  # Atomic publication, fails if another writer won.
    return digest


def backup(source: Path, target: Path) -> str:
    return _publish(source, target, checksum=None)


def restore(snapshot: Path, target: Path, checksum: str) -> str:
    return _publish(snapshot, target, checksum=checksum)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("backup", "restore"):
        command = commands.add_parser(name)
        command.add_argument("source", type=Path)
        command.add_argument("destination", type=Path)
        if name == "restore":
            command.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        if args.action == "backup":
            result = backup(args.source, args.destination)
        else:
            result = restore(args.source, args.destination, args.sha256)
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"{args.action} failed: {error}\n")
    print(result)


if __name__ == "__main__":
    main()
