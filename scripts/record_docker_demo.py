"""Record a browser walkthrough of the real SplitLab Docker Compose app."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
VIDEO_DIR = ARTIFACTS / "browser"
WEBM_OUTPUT = ARTIFACTS / "splitlab-docker-launch.webm"
MP4_OUTPUT = ARTIFACTS / "splitlab-docker-launch.mp4"


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=str(VIDEO_DIR),
            record_video_size={"width": 1280, "height": 720},
        )
        page = context.new_page()

        page.goto("http://127.0.0.1:8000", wait_until="networkidle", timeout=60_000)
        page.wait_for_selector("#products .product-card", timeout=30_000)
        page.wait_for_timeout(1800)

        # Choose the real first catalogue item: headphones, 8,000 RUB.
        page.locator("#products .pick-button").first.click()
        page.wait_for_timeout(1000)

        # Run the documented synthetic example: disposable income 45,000,
        # baseline 13,500, no-history multiplier 0.75, final limit 10,100.
        page.locator('input[name="income"]').fill("90000")
        page.locator('input[name="monthly_expenses"]').fill("35000")
        page.locator('input[name="existing_obligations"]').fill("10000")
        page.locator('select[name="history"]').select_option("no_history")
        page.locator('input[name="requested_amount"]').fill("8000")
        page.locator("#assessment-form button[type=submit]").click()
        page.wait_for_function(
            "() => document.querySelector('#assessment-result')?.innerText.replace(/\\s/g, '').includes('10100')",
            timeout=30_000,
        )
        page.wait_for_timeout(3500)

        # Show the actual four-part schedule and a pair of simulated delays.
        page.locator("#simulator").scroll_into_view_if_needed()
        page.wait_for_timeout(1200)
        page.locator('input[name="purchase_amount"]').fill("8000")
        page.locator('input[name="first_payment_date"]').fill("2026-12-10")
        delays = page.locator('input[name="late_days"]')
        delays.nth(0).fill("0")
        delays.nth(1).fill("5")
        delays.nth(2).fill("0")
        delays.nth(3).fill("2")
        page.locator("#simulation-form button[type=submit]").click()
        page.wait_for_selector("#simulation-result .schedule-list .schedule-row", timeout=30_000)
        page.wait_for_timeout(4500)

        page.locator("footer").scroll_into_view_if_needed()
        page.wait_for_timeout(1800)

        # Closing the context flushes the Playwright video to disk.
        context.close()
        browser.close()

    videos = list(VIDEO_DIR.rglob("*.webm"))
    if not videos:
        contents = [str(path.relative_to(ROOT)) for path in VIDEO_DIR.rglob("*")]
        raise RuntimeError(f"No browser recording was produced. Video dir contents: {contents}")

    shutil.copy2(videos[0], WEBM_OUTPUT)
    if WEBM_OUTPUT.stat().st_size < 50_000:
        raise RuntimeError("The WebM recording is unexpectedly small.")

    # MP4 is a convenience copy; the WebM remains the primary recording.
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(WEBM_OUTPUT),
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", "-an", str(MP4_OUTPUT),
            ],
            check=True,
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        print(f"MP4 conversion complete: {MP4_OUTPUT}")
    except FileNotFoundError:
        print("ffmpeg is not installed; retaining the original WebM recording.")

    print(f"Recorded browser walkthrough: {WEBM_OUTPUT} ({WEBM_OUTPUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
