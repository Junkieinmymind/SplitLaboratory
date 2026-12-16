"""Test the wheel checker against synthetic ZIP archives."""

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "scripts" / "check_wheel.py"
SYNTHETIC_MARKER = "SYNTHETIC-WHEEL-CONTENT-MUST-NOT-BE-PRINTED"
PACKAGE_FILES = {
    "splitlab/static/index.html": b"<html>demo</html>",
    "splitlab/static/app.js": b"const demo = true;",
    "splitlab/static/styles.css": b"body { color: black; }",
    "splitlab/data/products.json": json.dumps(
        [{"id": "fictional-item", "name": "Synthetic item"}]
    ).encode(),
    "splitlab/backup.py": b"def backup(): pass",
}


def _write_wheel(path: Path, *, files: dict[str, bytes] | None = None) -> None:
    members = PACKAGE_FILES if files is None else files
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in members.items():
            archive.writestr(name, content)


def _run(wheel: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CHECKER), str(wheel)],
        cwd=ROOT,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_wheel_checker_accepts_required_nonempty_assets_and_valid_products_json(tmp_path):
    wheel = tmp_path / "synthetic.whl"
    _write_wheel(wheel)

    result = _run(wheel)

    assert result.returncode == 0, result.stderr
    assert result.stdout == "Wheel contents verified\n"
    assert result.stderr == ""


def test_wheel_checker_rejects_missing_asset_and_invalid_products_json(tmp_path):
    missing_wheel = tmp_path / "missing.whl"
    missing_files = PACKAGE_FILES.copy()
    del missing_files["splitlab/static/app.js"]
    _write_wheel(missing_wheel, files=missing_files)

    empty_wheel = tmp_path / "empty.whl"
    empty_files = PACKAGE_FILES | {"splitlab/static/styles.css": b""}
    _write_wheel(empty_wheel, files=empty_files)

    invalid_json_wheel = tmp_path / "invalid-json.whl"
    invalid_json_files = PACKAGE_FILES | {
        "splitlab/data/products.json": SYNTHETIC_MARKER.encode()
    }
    _write_wheel(invalid_json_wheel, files=invalid_json_files)

    missing = _run(missing_wheel)
    empty = _run(empty_wheel)
    invalid_json = _run(invalid_json_wheel)

    assert missing.returncode == 1
    assert "Missing required files: splitlab/static/app.js" in missing.stderr
    assert empty.returncode == 1
    assert "Required file is empty: splitlab/static/styles.css" in empty.stderr
    assert invalid_json.returncode == 1
    assert "Invalid JSON in splitlab/data/products.json" in invalid_json.stderr
    assert SYNTHETIC_MARKER not in (
        missing.stdout
        + missing.stderr
        + empty.stdout
        + empty.stderr
        + invalid_json.stdout
        + invalid_json.stderr
    )


@pytest.mark.parametrize(
    "forbidden_path",
    [
        ".env",
        "splitlab/data/private.sqlite3",
        "splitlab/data/private.sqlite3-wal",
        "splitlab/data/private.sqlite3-shm",
    ],
)
def test_wheel_checker_rejects_environment_and_sqlite_files_without_printing_content(
    tmp_path, forbidden_path
):
    wheel = tmp_path / "unexpected-data.whl"
    members = PACKAGE_FILES | {forbidden_path: SYNTHETIC_MARKER.encode()}
    _write_wheel(wheel, files=members)

    result = _run(wheel)

    assert result.returncode == 1
    assert "Forbidden local data file" in result.stderr
    assert SYNTHETIC_MARKER not in result.stdout + result.stderr


def test_wheel_checker_reports_malformed_archive_without_extracting_it(tmp_path):
    wheel = tmp_path / "broken.whl"
    wheel.write_bytes(b"not a zip archive")

    result = _run(wheel)

    assert result.returncode == 1
    assert "Wheel check failed" in result.stderr
    assert SYNTHETIC_MARKER not in result.stdout + result.stderr
