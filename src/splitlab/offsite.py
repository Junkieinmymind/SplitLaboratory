"""Encrypted restic archive of a single verified SplitLab database."""

import argparse
import json
import logging
import os
import re
import sqlite3
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from splitlab.backup import _digest, restore

LOG = logging.getLogger(__name__)
HEX = re.compile(r"[a-f0-9]{64}")


def environment() -> dict[str, str]:
    repo = os.getenv("SPLITLAB_RESTIC_REPOSITORY", "").strip()
    url = urlsplit(repo.removeprefix("s3:"))
    if not (repo.startswith("s3:https://") and url.hostname and url.path.strip("/")):
        raise ValueError("Expected s3:https://host/bucket/prefix")
    if url.username is not None or url.query or url.fragment:
        raise ValueError("Use separate credentials")
    env = {"RESTIC_REPOSITORY": repo}
    for key in ("RESTIC_PASSWORD", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        if not os.getenv(key, "").strip():
            raise ValueError(f"Missing {key}")
        env[key] = os.environ[key]
    for key in ("PATH", "HOME", "SYSTEMROOT", "SSL_CERT_FILE", "AWS_DEFAULT_REGION", "AWS_SESSION_TOKEN"):
        if os.getenv(key):
            env[key] = os.environ[key]
    return env


def _call(env, *args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE):
    return subprocess.run(
        ["restic", "--no-cache", *args], env=env, stdin=stdin, stdout=stdout,
        stderr=subprocess.DEVNULL, timeout=180, check=True,
    ).stdout


def recover(env, snapshot: str, digest: str, target: Path) -> None:
    if not HEX.fullmatch(snapshot) or not HEX.fullmatch(digest):
        raise ValueError("Expected full snapshot ID and SHA-256")
    target = target.expanduser().absolute()
    if os.path.lexists(target):
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        downloaded = Path(temp) / "download.sqlite3"
        with downloaded.open("xb") as stream:
            _call(env, "dump", snapshot, "/events.sqlite3", stdout=stream)
        restore(downloaded, target, digest)


def archive(path: Path, env: dict[str, str]) -> str:
    digest = path.stem[-64:]
    if not HEX.fullmatch(digest) or _digest(path) != digest:
        raise ValueError("Daily snapshot checksum mismatch")
    tag = f"splitlab-{path.name[:10]}-{digest}"

    def candidates():
        return json.loads(_call(env, "snapshots", "--json", "--tag", tag))

    entries = candidates()
    if not entries:
        with path.open("rb") as stream:
            _call(env, "backup", "--stdin", "--stdin-filename", "events.sqlite3",
                  "--tag", tag, stdin=stream, stdout=subprocess.DEVNULL)
        entries = candidates()
    if not entries:
        raise RuntimeError("Missing offsite snapshot")
    snapshot = entries[-1]["id"]
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        recover(env, snapshot, digest, Path(temp) / "verified.sqlite3")
    LOG.info("Verified offsite snapshot %s SHA-256 %s", snapshot, digest)
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot")
    parser.add_argument("destination", type=Path)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        recover(environment(), args.snapshot, args.sha256, args.destination)
    except (OSError, sqlite3.Error, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Recovery failed ({type(error).__name__})\n")
    print(args.sha256)


if __name__ == "__main__":
    main()
