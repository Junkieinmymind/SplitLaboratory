"""Isolated configuration and failure paths for remote recovery."""

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from splitlab import offsite


class OffsiteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, {
            "SPLITLAB_RESTIC_REPOSITORY": "s3:https://example.invalid/bucket/test",
            "RESTIC_PASSWORD": "fake-secret",
            "AWS_ACCESS_KEY_ID": "fake-key",
            "AWS_SECRET_ACCESS_KEY": "fake-access",
            "TELEGRAM_BOT_TOKEN": "private",
            "AUTH_JWT_SECRET": "private",
            "RESTIC_PASSWORD_COMMAND": "unused",
        })
        env.start()
        self.addCleanup(env.stop)

    def test_explicit_environment(self):
        env = offsite.environment()
        for key in ("AUTH_JWT_SECRET", "TELEGRAM_BOT_TOKEN", "RESTIC_PASSWORD_COMMAND"):
            self.assertNotIn(key, env)
        with patch.object(subprocess, "run") as run:
            offsite._call(env, "snapshots")
            self.assertNotIn("fake-secret", str(run.call_args.args))
            self.assertTrue(run.call_args.kwargs["check"])
            self.assertGreater(run.call_args.kwargs["timeout"], 0)

    def test_bad_configuration(self):
        for url in ("s3:http://example.invalid/bucket", "/tmp/local",
                    "s3:https://user:password@example.invalid/b", "s3:https://example.invalid/"):
            with patch.dict(os.environ, SPLITLAB_RESTIC_REPOSITORY=url):
                with self.assertRaises(ValueError):
                    offsite.environment()
        with patch.dict(os.environ, RESTIC_PASSWORD=""):
            with self.assertRaises(ValueError):
                offsite.environment()

    def test_invalid_id_and_no_overwrite(self):
        path = self.root / "live.sqlite3"
        path.write_bytes(b"keep")
        with patch.object(offsite, "_call") as call:
            with self.assertRaises(ValueError):
                offsite.recover({}, "latest", "a" * 64, path)
            with self.assertRaises(FileExistsError):
                offsite.recover({}, "b" * 64, "a" * 64, path)
            call.assert_not_called()
        self.assertEqual(path.read_bytes(), b"keep")

    def test_corrupt_download_is_discarded(self):
        target = self.root / "recovered.sqlite3"

        def damaged(*args, stdout):
            stdout.write(b"corrupted")

        with patch.object(offsite, "_call", damaged), self.assertRaisesRegex(ValueError, "SHA-256"):
            offsite.recover({}, "1" * 64, "2" * 64, target)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_duplicate_retry_after_upload_does_not_reupload(self):
        content = b"fixture"
        digest = hashlib.sha256(content).hexdigest()
        path = self.root / f"2026-12-16-{digest}.sqlite3"
        path.write_bytes(content)
        snapshot = "b" * 64
        entries = json.dumps([{"id": snapshot}])
        with patch.object(offsite, "_call", return_value=entries) as call, patch.object(
            offsite, "recover"
        ) as recover:
            self.assertEqual(offsite.archive(path, {}), snapshot)
            self.assertEqual(call.call_count, 1)
            self.assertEqual(call.call_args.args[1], "snapshots")
            self.assertEqual(recover.call_args.args[1:3], (snapshot, digest))

    def test_changed_source_never_uploaded(self):
        path = self.root / ("0" * 64 + ".sqlite3")
        path.write_bytes(b"changed")
        with patch.object(offsite, "_call") as call, self.assertRaises(ValueError):
            offsite.archive(path, {})
        call.assert_not_called()
