"""Start a single Railway instance with a dedicated, persistent SQLite volume."""

import os
import sys
from pathlib import Path


def configure(env):
    if env.get("RAILWAY_VOLUME_MOUNT_PATH") != "/data":
        raise SystemExit("Attach a persistent Railway volume at /data")
    env["SPLITLAB_ENV"] = "production"
    env["SPLITLAB_DB_PATH"] = "/data/splitlab/events.sqlite3"
    args = ["--container", "--port", env.get("PORT", "8000")]
    if env.get("TELEGRAM_BOT_TOKEN", "").strip():
        if not env.get("TELEGRAM_WEBAPP_URL", "").strip():
            domain = env.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
            if not domain:
                raise SystemExit("Generate a public domain before enabling the Telegram bot")
            env["TELEGRAM_WEBAPP_URL"] = f"https://{domain}"
        args.append("--telegram")
    return args


def prepare_copies(directory):
    """Run after dropping privileges and before the ORM opens an existing database."""
    from datetime import UTC, datetime

    from splitlab.daily_backup import run_daily

    root = directory / "copies"
    if root.is_symlink():
        raise SystemExit("Unsafe backup directory")
    root.mkdir(mode=0o700, exist_ok=True)
    source = directory / "events.sqlite3"
    if source.is_file() and source.stat().st_size:
        run_daily(source, root, datetime.now(UTC).date())
        print("Verified daily backup before startup", flush=True)


def main():
    import pwd

    args = configure(os.environ)
    mounts = Path("/proc/self/mountinfo").read_bytes().splitlines()
    if not any(row.split()[4] == b"/data" for row in mounts):
        raise SystemExit("Missing /data mount; refusing temporary SQLite storage")
    user = pwd.getpwnam("appuser")
    directory = Path("/data/splitlab")
    if os.getuid() == 0:
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink():
            raise SystemExit("Unexpected symlink in volume")
        os.chown(directory, user.pw_uid, user.pw_gid, follow_symlinks=False)
        os.setgroups([])
        os.setgid(user.pw_gid)
        os.setuid(user.pw_uid)
        os.environ["HOME"] = user.pw_dir
    directory.mkdir(mode=0o700, exist_ok=True)
    if not os.access(directory, os.W_OK | os.X_OK):
        raise SystemExit("Volume not writable by appuser. Set RAILWAY_RUN_UID=0 for setup.")
    if os.getenv("SPLITLAB_BACKUP_DIR") == "/data/splitlab/copies":
        prepare_copies(directory)
    os.execv(sys.executable, [sys.executable, "-m", "splitlab", *args])


if __name__ == "__main__":
    main()
