"""Verify that a SplitLab wheel contains required assets and no local data."""

import argparse
import json
import zipfile
from pathlib import Path, PurePosixPath

REQUIRED_FILES = frozenset(
    {
        "splitlab/static/index.html",
        "splitlab/static/app.js",
        "splitlab/static/styles.css",
        "splitlab/data/products.json",
        "splitlab/backup.py",
    }
)
PRODUCTS_FILE = "splitlab/data/products.json"


def _is_forbidden(name: str) -> bool:
    filename = PurePosixPath(name).name.lower()
    return (
        filename == ".env"
        or filename.startswith(".env.")
        or filename.endswith(".env")
        or filename.endswith((".db", ".sqlite", ".sqlite3", "-wal", "-shm"))
    )


def check_wheel(path: Path) -> None:
    if path.suffix.lower() != ".whl":
        raise ValueError("Expected a .whl file")

    with zipfile.ZipFile(path) as archive:
        files = {item.filename for item in archive.infolist() if not item.is_dir()}
        forbidden = sorted(name for name in files if _is_forbidden(name))
        if forbidden:
            raise ValueError(f"Forbidden local data file: {forbidden[0]}")

        missing = sorted(REQUIRED_FILES - files)
        if missing:
            raise ValueError(f"Missing required files: {', '.join(missing)}")

        for name in sorted(REQUIRED_FILES):
            if not archive.read(name).strip():
                raise ValueError(f"Required file is empty: {name}")

        try:
            json.loads(archive.read(PRODUCTS_FILE))
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValueError(f"Invalid JSON in {PRODUCTS_FILE}") from error


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    args = parser.parse_args()
    try:
        check_wheel(args.wheel)
    except (OSError, RuntimeError, ValueError, zipfile.BadZipFile) as error:
        parser.exit(1, f"Wheel check failed: {error}\n")
    print("Wheel contents verified")


if __name__ == "__main__":
    main()
