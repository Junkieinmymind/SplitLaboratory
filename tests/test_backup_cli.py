"""Exercise the backup and restore command-line interface in isolated processes."""

import hashlib
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLES = (
    "demo_events",
    "users",
    "demo_profiles",
    "products",
    "underwriting_applications",
    "underwriting_decisions",
    "orders",
    "payment_plans",
    "installments",
    "wallets",
    "wallet_transactions",
    "payments",
    "reminders",
    "application_replays",
    "audit_log",
    "telegram_links",
    "telegram_launches",
)
SYNTHETIC_MARKER = "SYNTHETIC-CLI-OUTPUT-CHECK"


def _database(path: Path) -> None:
    with closing(sqlite3.connect(path)) as db:
        for table in TABLES:
            db.execute(f'CREATE TABLE "{table}" (id INTEGER PRIMARY KEY, note TEXT)')
        db.execute("INSERT INTO users (note) VALUES (?)", (SYNTHETIC_MARKER,))
        db.commit()


def _run(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "splitlab.backup", *arguments],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_backup_restore_cli_supports_unicode_paths_and_reports_independent_sha256(tmp_path):
    source = tmp_path / "исходная база.sqlite3"
    snapshot = tmp_path / "резервная копия/snapshot.sqlite3"
    restored = tmp_path / "восстановленная база.sqlite3"
    _database(source)

    backup_result = _run("backup", str(source), str(snapshot))
    expected_digest = hashlib.sha256(snapshot.read_bytes()).hexdigest()

    assert backup_result.returncode == 0, backup_result.stderr
    assert backup_result.stdout == f"{expected_digest}\n"
    assert SYNTHETIC_MARKER not in backup_result.stdout + backup_result.stderr

    restore_result = _run(
        "restore", str(snapshot), str(restored), "--sha256", expected_digest
    )

    assert restore_result.returncode == 0, restore_result.stderr
    assert restore_result.stdout == f"{expected_digest}\n"
    assert SYNTHETIC_MARKER not in restore_result.stdout + restore_result.stderr
    with closing(sqlite3.connect(restored)) as db:
        assert db.execute("SELECT note FROM users").fetchone() == (SYNTHETIC_MARKER,)


def test_restore_cli_requires_sha256_and_rejects_an_invalid_digest(tmp_path):
    source = tmp_path / "snapshot.sqlite3"
    missing_destination = tmp_path / "missing-checksum.sqlite3"
    invalid_destination = tmp_path / "invalid-checksum.sqlite3"
    _database(source)

    missing = _run("restore", str(source), str(missing_destination))
    invalid = _run(
        "restore", str(source), str(invalid_destination), "--sha256", "not-a-digest"
    )

    assert missing.returncode == 2
    assert "--sha256" in missing.stderr
    assert not missing_destination.exists()
    assert invalid.returncode == 1
    assert "restore failed: SHA-256 mismatch" in invalid.stderr
    assert not invalid_destination.exists()
    assert SYNTHETIC_MARKER not in missing.stdout + missing.stderr + invalid.stdout + invalid.stderr


def test_backup_cli_reports_existing_destination_and_missing_source_without_damage(tmp_path):
    source = tmp_path / "source.sqlite3"
    destination = tmp_path / "existing.sqlite3"
    missing_source = tmp_path / "absent.sqlite3"
    missing_destination = tmp_path / "not-created.sqlite3"
    _database(source)
    original_destination = b"existing synthetic destination"
    destination.write_bytes(original_destination)

    repeated = _run("backup", str(source), str(destination))
    missing = _run("backup", str(missing_source), str(missing_destination))

    assert repeated.returncode == 1
    assert "backup failed" in repeated.stderr
    assert destination.read_bytes() == original_destination
    assert missing.returncode == 1
    assert "backup failed" in missing.stderr
    assert not missing_destination.exists()
    assert SYNTHETIC_MARKER not in repeated.stdout + repeated.stderr + missing.stdout + missing.stderr
