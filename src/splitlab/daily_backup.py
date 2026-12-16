"""Optional daily recovery drill for the single-instance SplitLab service."""

import asyncio
import logging
import os
import re
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

from splitlab import offsite
from splitlab.backup import _check_path, _digest, backup, restore

LOG = logging.getLogger(__name__)
NAME = re.compile(r"(\d{4}-\d{2}-\d{2})-([a-f0-9]{32})-([a-f0-9]{64})\.sqlite3")
KEEP = 7


def _snapshots(folder: Path, today: date):
    for path in sorted(folder.iterdir(), reverse=True):
        match = NAME.fullmatch(path.name)
        if not match or path.is_symlink() or not path.is_file():
            continue
        try:
            day = date.fromisoformat(match[1])
            _check_path(path)
        except ValueError:
            continue
        if day <= today:
            yield day, path, match[3]


def _rotate(folder: Path, today: date) -> None:
    retained = set()
    for day, path, digest in _snapshots(folder, today):
        if _digest(path) != digest:
            LOG.warning("Skipping damaged snapshot for %s", day)
            continue
        if len(retained) < KEEP or day in retained:
            retained.add(day)
        else:
            path.unlink()


def run_daily(source: Path, root: Path, today: date) -> Path:
    """Use a dedicated directory per database. Publish only after a real restore."""
    source = source.expanduser().resolve(strict=True)
    folder = root.expanduser().resolve(strict=True) / "splitlab-daily"
    if folder.is_symlink() or source.is_relative_to(folder):
        raise ValueError("Unsafe daily backup directory")
    folder.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        restored = Path(temp) / "check.sqlite3"
        published = None
        for day, path, digest in _snapshots(folder, today):
            if day != today:
                break
            if _digest(path) == digest:
                restore(path, restored, digest)
                published = path
                break
            LOG.warning("Damaged daily snapshot for %s", today)
        if published is None:
            staged = Path(temp) / "candidate.sqlite3"
            digest = backup(source, staged)
            restore(staged, restored, digest)
            published = folder / f"{today}-{uuid4().hex}-{digest}.sqlite3"
            os.link(staged, published)
    _rotate(folder, today)
    if os.getenv("SPLITLAB_RESTIC_REPOSITORY", "").strip():
        offsite.archive(published, offsite.environment())
    return published


async def _worker(source: Path, root: Path, stop: asyncio.Event) -> None:
    last_success = None
    while not stop.is_set():
        today = datetime.now(UTC).date()
        if today != last_success:
            try:
                path = await asyncio.to_thread(run_daily, source, root, today)
            except Exception as error:
                LOG.error("Daily backup failed (%s), retry in 5 minutes", type(error).__name__)
            else:
                last_success = today
                LOG.info("Verified daily backup %s", path.name)
        try:
            await asyncio.wait_for(stop.wait(), timeout=300)
        except TimeoutError:
            pass


@asynccontextmanager
async def daily_backups(source: Path) -> AsyncIterator[None]:
    location = os.getenv("SPLITLAB_BACKUP_DIR", "").strip()
    if not location:
        if os.getenv("SPLITLAB_RESTIC_REPOSITORY", "").strip():
            LOG.error("Offsite backup inactive: missing SPLITLAB_BACKUP_DIR")
        yield
        return
    stop = asyncio.Event()
    task = asyncio.create_task(_worker(source, Path(location), stop))
    try:
        yield
    finally:
        stop.set()
        await task
