"""Manual Chrome/WebDriver viewport smoke against an isolated local SplitLab app."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
WIDTHS = (320, 375, 768)
HEIGHT = 900
HOST = "127.0.0.1"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return int(sock.getsockname()[1])


def http_json(url: str, body: dict | None = None, *, method: str | None = None,
              timeout: float = 10) -> dict:
    data = None if body is None else json.dumps(body).encode()
    request = Request(
        url, data=data, method=method,
        headers={"Accept": "application/json", "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {detail[:300]}") from exc
    except (OSError, URLError, TimeoutError) as exc:
        raise RuntimeError(f"Local request failed: {exc}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected local response")
    return payload.get("value", payload)


class Browser:
    def __init__(self, port: int):
        self.origin = f"http://{HOST}:{port}"
        self.session: str | None = None

    def call(self, path: str, body: dict | None = None, *, method: str | None = None):
        return http_json(self.origin + path, body, method=method, timeout=30)

    @property
    def base(self) -> str:
        if not self.session:
            raise RuntimeError("WebDriver session is not active")
        return "/session/" + self.session

    def start(self) -> None:
        for _ in range(100):
            try:
                if self.call("/status").get("ready"):
                    break
            except RuntimeError:
                time.sleep(0.1)
        else:
            raise RuntimeError("ChromeDriver did not become ready")
        capabilities = {
            "browserName": "chrome",
            "goog:chromeOptions": {
                "args": ["--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
                         "--force-device-scale-factor=1"]
            },
        }
        self.session = self.call(
            "/session", {"capabilities": {"alwaysMatch": capabilities}}
        )["sessionId"]

    def js(self, code: str, args: list | None = None):
        return self.call(
            self.base + "/execute/sync",
            {"script": code, "args": args or []},
        )

    def viewport(self, width: int) -> None:
        self.call(self.base + "/goog/cdp/execute", {
            "cmd": "Emulation.setDeviceMetricsOverride",
            "params": {"width": width, "height": HEIGHT, "deviceScaleFactor": 1, "mobile": True},
        })
        actual = self.js("return window.innerWidth")
        if actual != width:
            offenders = self.js("return [...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>arguments[0]+1).slice(0,8).map(e=>[e.tagName,e.id,e.className.toString()])", [width])
            raise AssertionError(f"viewport requested={width}, actual={actual}, overflow={offenders}")

    def navigate(self, url: str) -> None:
        self.call(self.base + "/url", {"url": url})

    def wait(self, expression: str, timeout: float = 15) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.js("return Boolean(" + expression + ")"):
                return
            time.sleep(0.1)
        raise AssertionError("Timed out waiting for: " + expression)

    def close(self) -> None:
        if self.session:
            try:
                self.call(self.base, method="DELETE")
            except RuntimeError:
                pass
            self.session = None


def set_value(browser: Browser, selector: str, value: str) -> None:
    browser.js(
        """
        const element = document.querySelector(arguments[0]);
        if (!element) throw new Error('missing form control');
        const setter = Object.getOwnPropertyDescriptor(
          Object.getPrototypeOf(element), 'value'
        )?.set;
        if (setter) setter.call(element, arguments[1]);
        else element.value = arguments[1];
        element.dispatchEvent(new Event('input', {bubbles: true}));
        element.dispatchEvent(new Event('change', {bubbles: true}));
        """,
        [selector, value],
    )


def diagnostics(browser: Browser) -> dict:
    return browser.js("""
      const width = document.documentElement.clientWidth;
      const scrollWidth = Math.max(
        document.documentElement.scrollWidth,
        document.body ? document.body.scrollWidth : 0
      );
      const selector = element => element.id ? '#' + element.id :
        element.tagName.toLowerCase() +
        [...element.classList].slice(0, 2).map(name => '.' + name).join('');
      const selectors = [...document.body.querySelectorAll('*')]
        .filter(element => {
          const rect = element.getBoundingClientRect();
          return getComputedStyle(element).position !== 'fixed' &&
            rect.width > 0 && rect.height > 0 &&
            (rect.right > width + 1 || rect.left < -1);
        }).slice(0, 8).map(selector);
      return {
        viewport: window.innerWidth, documentWidth: scrollWidth,
        clientWidth: width, overflow: scrollWidth > width, selectors
      };
    """)


def assert_no_overflow(browser: Browser, width: int, stage: str) -> None:
    result = diagnostics(browser)
    if result["viewport"] != width or result["overflow"]:
        raise AssertionError(
            f"{stage}: viewport={width}, documentWidth={result['documentWidth']}, "
            f"clientWidth={result['clientWidth']}, selectors={result['selectors']}"
        )


def assert_controls(browser: Browser, selectors: list[str], width: int, stage: str) -> None:
    results = browser.js("""
      return arguments[0].map(selector => {
        const element = document.querySelector(selector);
        if (!element) return {selector, exists: false};
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return {
          selector, exists: true,
          visible: !element.hidden && style.display !== 'none' &&
            style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0,
          enabled: !('disabled' in element) || !element.disabled,
          inside: rect.left >= -1 && rect.right <= window.innerWidth + 1
        };
      });
    """, [selectors])
    for item in results:
        if not item["exists"] or not item["visible"] or not item["inside"]:
            raise AssertionError(
                f"{stage}: viewport={width}, selector={item['selector']}, "
                f"visible={item['visible']}, inside={item['inside']}"
            )
        if not item["enabled"]:
            raise AssertionError(
                f"{stage}: viewport={width}, selector={item['selector']} is disabled"
            )


def start_server(database: Path, port: int) -> subprocess.Popen:
    env = os.environ.copy()
    env.update({
        "AUTH_JWT_SECRET": "viewport-smoke-synthetic-secret-" + "x" * 32,
        "SPLITLAB_DB_PATH": str(database),
        "SPLITLAB_ENV": "development",
        "TELEGRAM_BOT_TOKEN": "",
        "GIGACHAT_CREDENTIALS": "",
    })
    return subprocess.Popen(
        [sys.executable, "-m", "splitlab", "--port", str(port)],
        cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def wait_for_server(process: subprocess.Popen, port: int) -> None:
    url = f"http://{HOST}:{port}/api/health"
    for _ in range(120):
        if process.poll() is not None:
            raise RuntimeError(f"SplitLab exited with code {process.returncode}")
        try:
            if http_json(url).get("status") == "ok":
                return
        except RuntimeError:
            time.sleep(0.1)
    raise RuntimeError("SplitLab did not become healthy")


def run_checks(browser: Browser, origin: str) -> None:
    browser.navigate(origin + "/")
    browser.wait("!document.querySelector('#auth-section').hidden")
    for width in WIDTHS:
        browser.viewport(width)
        assert_no_overflow(browser, width, "login form")
        assert_controls(browser, [
            "#login-form", "#login-form [name=username]",
            "#login-form [name=password]", "#login-form button[type=submit]",
        ], width, "login form")

    username = "viewport_" + str(os.getpid())
    browser.js("document.querySelector('#show-register').click()")
    set_value(browser, "#register-form [name=username]", username)
    set_value(browser, "#register-form [name=password]", "Synthetic viewport password 123")
    browser.js("document.querySelector('#register-form button[type=submit]').click()")
    browser.wait("!document.querySelector('#workspace').hidden")
    browser.wait("!document.querySelector('#profile-save').disabled")

    browser.js("document.querySelector('#profile-panel').open = true")
    set_value(browser, "#profile-alias", "Viewport Demo")
    set_value(browser, "#profile-income", "90000")
    set_value(browser, "#profile-monthly-expenses", "35000")
    set_value(browser, "#profile-existing-obligations", "10000")
    browser.js("document.querySelector('#profile-consent').click()")
    browser.wait("!document.querySelector('#profile-save').disabled")

    # Check the profile's enabled save action before committing the synthetic fixture.
    for width in WIDTHS:
        browser.viewport(width)
        assert_no_overflow(browser, width, "profile editor")
        assert_controls(browser, [
            "#profile-panel summary", "#profile-save", "#profile-use",
            "#profile-reload", "#profile-consent",
        ], width, "profile editor")

    browser.js("document.querySelector('#profile-save').click()")
    browser.wait("!document.querySelector('#profile-delete').hidden")
    browser.wait("document.querySelector('#user-name').textContent === 'Viewport Demo'")

    for width in WIDTHS:
        browser.viewport(width)
        assert_no_overflow(browser, width, "authenticated workspace")
        assert_controls(browser, [
            "#profile-panel summary", "#profile-use", "#profile-reload",
            "#profile-delete", "#topup-form [name=amount]",
            "#topup-form button[type=submit]", "#wallet-balance",
        ], width, "profile and wallet controls")

    set_value(browser, "#topup-form [name=amount]", "100")
    browser.js("document.querySelector('#topup-form button[type=submit]').click()")
    browser.wait("!document.querySelector('#topup-form button[type=submit]').disabled")
    browser.wait("document.querySelector('#transactions-list .data-row')")

    browser.js("""
      const probe = document.createElement('div');
      probe.id = 'viewport-overflow-probe';
      probe.style.cssText = 'position:absolute;left:100vw;top:0;width:80px;height:20px';
      document.body.append(probe);
    """)
    injected = diagnostics(browser)
    if not injected["overflow"] or "#viewport-overflow-probe" not in injected["selectors"]:
        raise AssertionError(
            f"synthetic overflow not diagnosed: viewport={injected['viewport']}, "
            f"selectors={injected['selectors']}"
        )
    browser.js("document.querySelector('#viewport-overflow-probe').remove()")
    for width in WIDTHS:
        browser.viewport(width)
        assert_no_overflow(browser, width, "after synthetic overflow removal")

    print("PASS: login form at 320, 375 and 768 CSS px")
    print("PASS: synthetic profile and wallet controls at 320, 375 and 768 CSS px")
    print("PASS: virtual wallet top-up using synthetic funds")
    print("PASS: injected overflow detected and removed; no remaining horizontal overflow")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Local Chrome viewport smoke using a temporary SQLite database."
    )
    parser.add_argument("--driver", help="ChromeDriver executable; defaults to PATH/CHROMEWEBDRIVER.")
    args = parser.parse_args()

    driver_binary = args.driver or shutil.which("chromedriver")
    if not driver_binary and os.environ.get("CHROMEWEBDRIVER"):
        configured = Path(os.environ["CHROMEWEBDRIVER"])
        driver_binary = str(configured / "chromedriver" if configured.is_dir() else configured)
    if not driver_binary or not Path(driver_binary).is_file():
        parser.error("ChromeDriver not found; pass --driver or set CHROMEWEBDRIVER")

    server_port, driver_port = free_port(), free_port()
    with tempfile.TemporaryDirectory(prefix="splitlab-viewport-", ignore_cleanup_errors=True) as directory:
        server = start_server(Path(directory) / "viewport.sqlite3", server_port)
        driver_process = None
        browser = Browser(driver_port)
        try:
            wait_for_server(server, server_port)
            driver_process = subprocess.Popen(
                [str(driver_binary), f"--port={driver_port}", f"--allowed-ips={HOST}"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            browser.start()
            run_checks(browser, f"http://{HOST}:{server_port}")
        finally:
            browser.close()
            for process in (driver_process, server):
                if process and process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
