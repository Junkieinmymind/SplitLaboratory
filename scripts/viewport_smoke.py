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
DRIVER_HOST = "127.0.0.1"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind((DRIVER_HOST, 0))
        return int(sock.getsockname()[1])


def request_json(url: str, body: dict | None = None, *, timeout: float = 5) -> dict:
    data = None if body is None else json.dumps(body).encode()
    request = Request(
        url,
        data=data,
        headers={"Accept": "application/json", "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"WebDriver HTTP {exc.code}: {detail[:500]}") from exc
    except (OSError, URLError, TimeoutError) as exc:
        raise RuntimeError(f"Local request failed: {exc}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected response from local service")
    return payload.get("value", payload)


class WebDriver:
    def __init__(self, port: int):
        self.origin = f"http://{DRIVER_HOST}:{port}"
        self.session: str | None = None

    def call(self, path: str, body: dict | None = None, *, timeout: float = 30):
        return request_json(self.origin + path, body, timeout=timeout)

    def start(self) -> None:
        for _ in range(100):
            try:
                status = self.call("/status")
                if status.get("ready"):
                    break
            except RuntimeError:
                time.sleep(0.1)
        else:
            raise RuntimeError("ChromeDriver did not become ready")

        options = {
            "browserName": "chrome",
            "goog:chromeOptions": {
                "args": [
                    "--headless=new",
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    "--force-device-scale-factor=1",
                ]
            },
        }
        result = self.call("/session", {"capabilities": {"alwaysMatch": options}})
        self.session = result["sessionId"]

    @property
    def base(self) -> str:
        if not self.session:
            raise RuntimeError("WebDriver session is not started")
        return "/session/" + self.session

    def js(self, code: str):
        result = self.call(
            self.base + "/execute/sync",
            {"script": code, "args": []},
        )
        if isinstance(result, dict) and result.get("error"):
            raise RuntimeError("Browser script failed: " + str(result["error"])[:300])
        return result

    def viewport(self, width: int) -> None:
        self.call(
            self.base + "/goog/cdp/execute",
            {
                "cmd": "Emulation.setDeviceMetricsOverride",
                "params": {
                    "width": width,
                    "height": HEIGHT,
                    "deviceScaleFactor": 1,
                    "mobile": True,
                },
            },
        )
        actual = self.js("return window.innerWidth")
        if actual != width:
            raise AssertionError(f"requested viewport={width}, actual viewport={actual}")

    def navigate(self, url: str) -> None:
        self.call(self.base + "/url", {"url": url})

    def wait(self, expression: str, *, timeout: float = 15) -> None:
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            last = self.js("return Boolean(" + expression + ")")
            if last:
                return
            time.sleep(0.1)
        raise AssertionError(f"Timed out waiting for browser condition: {expression}; last={last}")

    def close(self) -> None:
        if self.session:
            try:
                self.call(self.base, timeout=10)
            except RuntimeError:
                pass
            self.session = None


def diagnostics(driver: WebDriver) -> dict:
    result = driver.js(
        """
        const width = document.documentElement.clientWidth;
        const scrollWidth = Math.max(
          document.documentElement.scrollWidth,
          document.body ? document.body.scrollWidth : 0
        );
        const selector = element => {
          if (element.id) return '#' + element.id;
          const classes = [...element.classList].slice(0, 2);
          return element.tagName.toLowerCase() +
            (classes.length ? '.' + classes.join('.') : '');
        };
        const offenders = [...document.body.querySelectorAll('*')]
          .filter(element => {
            const rect = element.getBoundingClientRect();
            const style = getComputedStyle(element);
            return style.position !== 'fixed' &&
              rect.width > 0 && rect.height > 0 &&
              (rect.right > width + 1 || rect.left < -1);
          })
          .slice(0, 8)
          .map(selector);
        return {
          viewport: window.innerWidth,
          documentWidth: scrollWidth,
          clientWidth: width,
          overflow: scrollWidth > width,
          selectors: offenders
        };
        """
    )
    return result


def assert_no_overflow(driver: WebDriver, width: int, stage: str) -> None:
    result = diagnostics(driver)
    if result["viewport"] != width or result["overflow"]:
        raise AssertionError(
            f"{stage}: viewport={width}, documentWidth={result['documentWidth']}, "
            f"clientWidth={result['clientWidth']}, selectors={result['selectors']}"
        )


def assert_controls(driver: WebDriver, selectors: list[str], width: int, stage: str) -> None:
    result = driver.js(
        """
        const selectors = arguments[0];
        return selectors.map(selector => {
          const element = document.querySelector(selector);
          if (!element) return {selector, exists: false};
          const rect = element.getBoundingClientRect();
          const style = getComputedStyle(element);
          return {
            selector,
            exists: true,
            visible: !element.hidden && style.display !== 'none' &&
              style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0,
            enabled: !('disabled' in element) || !element.disabled,
            inside: rect.left >= -1 && rect.right <= window.innerWidth + 1
          };
        });
        """
    )
    for item in result:
        if not item["exists"] or not item["visible"] or not item["inside"]:
            raise AssertionError(
                f"{stage}: viewport={width}, selector={item['selector']}, "
                f"visible={item['visible']}, inside={item['inside']}"
            )
        if item["enabled"] is False:
            raise AssertionError(
                f"{stage}: viewport={width}, selector={item['selector']} is disabled"
            )


def set_value(driver: WebDriver, selector: str, value: str) -> None:
    driver.js(
        """
        const element = document.querySelector(arguments[0]);
        if (!element) throw new Error('missing control');
        const setter = Object.getOwnPropertyDescriptor(
          Object.getPrototypeOf(element), 'value'
        )?.set;
        if (setter) setter.call(element, arguments[1]);
        else element.value = arguments[1];
        element.dispatchEvent(new Event('input', {bubbles: true}));
        element.dispatchEvent(new Event('change', {bubbles: true}));
        """.replace("const element = document.querySelector(arguments[0]);",
                    "const element = document.querySelector(" + json.dumps(selector) + ");")
        .replace("setter.call(element, arguments[1]);",
                 "setter.call(element, " + json.dumps(value) + ");")
        .replace("else element.value = arguments[1];",
                 "else element.value = " + json.dumps(value) + ";")
    )


def start_server(database: Path, port: int) -> subprocess.Popen:
    env = os.environ.copy()
    env.update(
        {
            "AUTH_JWT_SECRET": "viewport-smoke-synthetic-secret-" + "x" * 32,
            "SPLITLAB_DB_PATH": str(database),
            "SPLITLAB_ENV": "development",
            "TELEGRAM_BOT_TOKEN": "",
            "GIGACHAT_CREDENTIALS": "",
        }
    )
    return subprocess.Popen(
        [sys.executable, "-m", "splitlab", "--port", str(port)],
        cwd=ROOT,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def wait_for_server(process: subprocess.Popen, port: int) -> None:
    url = f"http://127.0.0.1:{port}/api/health"
    for _ in range(120):
        if process.poll() is not None:
            raise RuntimeError(f"SplitLab server exited early with code {process.returncode}")
        try:
            payload = request_json(url)
            if payload.get("status") == "ok":
                return
        except RuntimeError:
            time.sleep(0.1)
    raise RuntimeError("SplitLab did not become healthy on its temporary local port")


def run(driver: WebDriver, base_url: str) -> None:
    driver.navigate(base_url + "/")
    driver.wait("!document.querySelector('#auth-section').hidden")
    for width in WIDTHS:
        driver.viewport(width)
        assert_no_overflow(driver, width, "login form")
        assert_controls(
            driver,
            [
                "#login-form",
                "#login-form [name=username]",
                "#login-form [name=password]",
                "#login-form button[type=submit]",
            ],
            width,
            "login form",
        )

    username = "viewport_" + str(os.getpid())
    driver.js("document.querySelector('#show-register').click()")
    set_value(driver, "#register-form [name=username]", username)
    set_value(driver, "#register-form [name=password]", "Synthetic viewport password 123")
    driver.js("document.querySelector('#register-form button[type=submit]').click()")
    driver.wait("!document.querySelector('#workspace').hidden")
    driver.wait("!document.querySelector('#profile-save').disabled")

    driver.js("document.querySelector('#profile-panel').open = true")
    set_value(driver, "#profile-alias", "Viewport Demo")
    set_value(driver, "#profile-form [name=income]", "90000")
    set_value(driver, "#profile-form [name=monthly_expenses]", "35000")
    set_value(driver, "#profile-form [name=existing_obligations]", "10000")
    driver.js("document.querySelector('#profile-consent').click()")
    driver.js("document.querySelector('#profile-save').click()")
    driver.wait("!document.querySelector('#profile-delete').hidden")
    driver.wait("document.querySelector('#user-name').textContent === 'Viewport Demo'")

    for width in WIDTHS:
        driver.viewport(width)
        assert_no_overflow(driver, width, "authenticated workspace")
        assert_controls(
            driver,
            [
                "#profile-panel summary",
                "#profile-save",
                "#profile-use",
                "#profile-reload",
                "#profile-delete",
                "#topup-form [name=amount]",
                "#topup-form button[type=submit]",
                "#wallet-balance",
            ],
            width,
            "profile and wallet controls",
        )

    # Exercise the actual wallet action using synthetic virtual money only.
    set_value(driver, "#topup-form [name=amount]", "100")
    driver.js("document.querySelector('#topup-form button[type=submit]').click()")
    driver.wait("!document.querySelector('#topup-form button[type=submit]').disabled")
    driver.wait("document.querySelector('#transactions-list .data-row')")

    # The diagnostic must catch an intentionally injected horizontal overflow.
    driver.js(
        """
        const probe = document.createElement('div');
        probe.id = 'viewport-overflow-probe';
        probe.style.cssText = 'position:absolute;left:100vw;top:0;width:80px;height:20px';
        document.body.append(probe);
        """
    )
    injected = diagnostics(driver)
    if not injected["overflow"] or "#viewport-overflow-probe" not in injected["selectors"]:
        raise AssertionError(
            "synthetic overflow was not diagnosed: "
            f"viewport={injected['viewport']}, selectors={injected['selectors']}"
        )
    driver.js("document.querySelector('#viewport-overflow-probe').remove()")
    for width in WIDTHS:
        driver.viewport(width)
        assert_no_overflow(driver, width, "after removing synthetic overflow")

    print("PASS: login form at 320, 375 and 768 CSS px")
    print("PASS: synthetic profile and wallet controls at 320, 375 and 768 CSS px")
    print("PASS: wallet top-up with synthetic virtual funds")
    print("PASS: injected overflow detected and removed; no remaining horizontal overflow")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run a manual local Chrome viewport smoke with a temporary SQLite DB."
    )
    parser.add_argument(
        "--driver",
        default=None,
        help="ChromeDriver executable (default: chromedriver or CHROMEWEBDRIVER).",
    )
    args = parser.parse_args()

    driver_binary = args.driver or shutil.which("chromedriver")
    if not driver_binary:
        configured = os.environ.get("CHROMEWEBDRIVER")
        if configured:
            candidate = Path(configured)
            driver_binary = str(candidate / "chromedriver" if candidate.is_dir() else candidate)
    if not driver_binary or not Path(driver_binary).is_file():
        parser.error("ChromeDriver not found; pass --driver or set CHROMEWEBDRIVER")

    server_port = free_port()
    driver_port = free_port()
    with tempfile.TemporaryDirectory(prefix="splitlab-viewport-") as directory:
        database = Path(directory) / "viewport.sqlite3"
        server = start_server(database, server_port)
        driver_process = None
        browser = WebDriver(driver_port)
        try:
            wait_for_server(server, server_port)
            driver_process = subprocess.Popen(
                [str(driver_binary), f"--port={driver_port}", f"--allowed-ips={DRIVER_HOST}"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            browser.start()
            run(browser, f"http://127.0.0.1:{server_port}")
        finally:
            browser.close()
            if driver_process and driver_process.poll() is None:
                driver_process.terminate()
                try:
                    driver_process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    driver_process.kill()
                    driver_process.wait(timeout=5)
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
