"""Run the defense scenario in a fresh process, just like the documented command."""

import os
import subprocess
import sys
from pathlib import Path


def test_sber_demo(tmp_path):
    root = Path(__file__).resolve().parents[1]
    report = tmp_path / "demo.html"
    command = [sys.executable, "-X", "utf8", str(root / "scripts/sber_demo.py"), "--html", str(report)]
    env = os.environ | {"SPLITLAB_DB_PATH": str(tmp_path / "must-not-exist" / "live.sqlite3")}
    result = subprocess.run(command, cwd=tmp_path, env=env, check=True, capture_output=True, encoding="utf-8", timeout=60)
    page = report.read_text(encoding="utf-8")
    assert page.count("<section ") == 7 and "<!-- STEPS -->" not in page
    assert all(f'href="#step-{i}"' in page for i in range(1, 8))
    for value in ("29.02.2032", "Покупка заблокирована", "Лимит 5 400 ₽", "3 из 4 вовремя"):
        assert value in page and value in result.stdout
    assert "Bearer " not in page and "demo_buyer" not in page
    assert list(tmp_path.iterdir()) == [report]
