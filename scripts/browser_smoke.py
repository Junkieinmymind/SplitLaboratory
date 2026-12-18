"""Exercise the local CI instance in Chrome using the runner's W3C WebDriver."""

import json
import os
import shutil
import subprocess
import time
from urllib.request import Request, urlopen


def call(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = Request("http://127.0.0.1:9515" + path, data=data,
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=30) as response:
        return json.load(response)["value"]


def test_browser():
    for _ in range(50):
        try:
            if call("/status")["ready"]:
                break
        except OSError:
            time.sleep(0.1)
    options = {"browserName": "chrome", "goog:chromeOptions": {
        "args": ["--headless", "--no-sandbox", "--window-size=390,844", "--disable-dev-shm-usage"]}}
    session = call("/session", {"capabilities": {"alwaysMatch": options}})["sessionId"]
    base = "/session/" + session
    def viewport(width):
        call(base + "/goog/cdp/execute", {
            "cmd": "Emulation.setDeviceMetricsOverride",
            "params": {"width": width, "height": 812, "deviceScaleFactor": 1, "mobile": True},
        })

    viewport(375)
    call(base + "/url", {"url": "http://127.0.0.1:8011/?source=telegram&product=headphones"})

    def js(code):
        return call(base + "/execute/sync", {"script": "const q=s=>document.querySelector(s);" + code, "args": []})

    def wait(expression):
        for _ in range(100):
            if js("return " + expression):
                return
            time.sleep(0.1)
        raise AssertionError(expression + " " + str(js(
            "return [...document.querySelectorAll('.form-message')].map(e=>e.textContent)")))

    assert js("return q('#tg-login').hidden && q('#mini-nav').offsetWidth === 0")
    js("""
       q('#show-register').click();
       q('#register-form [name=username]').value='browser_demo';
       q('#register-form [name=password]').value='browser fixture password';
       q('#register-form button').click();
    """)
    wait("!q('#workspace').hidden && q('.pick-button') && !q('#profile-save').disabled")
    wait("q('#selected-product-id').value === 'headphones'")
    assert js("""
        return !location.search.includes('product=') && q('#selected-product').textContent.includes('наушники')
          && !q('#orders-list .data-row') && !q('#decision-card .explanation');
    """)
    print("Telegram product selection passed without automatic submission")
    assert js("""
        return [...document.querySelectorAll('.product-card')].length === 5 &&
          [...document.querySelectorAll('.product-card')].every(card => {
            const icon = card.querySelector('svg use');
            return icon.getAttribute('href') === '#art-' + card.dataset.productId && icon.getBBox().width > 0;
          });
    """)
    for width in (320, 360, 375, 390, 430, 560, 600, 700):
        viewport(width)
        assert js("""
            const bar = q('#mini-nav');
            return bar.offsetWidth === window.innerWidth &&
              [...bar.children].every(b => b.offsetHeight >= 44 &&
                b.getBoundingClientRect().right <= window.innerWidth);
        """), f"Mini App navigation at {width}px"
        assert js("""
            return document.documentElement.scrollWidth <= innerWidth + 1 &&
              [...document.querySelectorAll('.product-card')].every(card =>
                card.scrollWidth <= card.clientWidth + 1 && card.querySelector('.pick-button').offsetHeight >= 44);
        """), f"Overflow at {width}px"
    viewport(390)
    js("""
       window.syncCalls = [];
       const previous = window.fetch;
       window.fetch = (url, opts) => { window.syncCalls.push([url,opts.method || 'GET']); return previous(url, opts); };
       window.dispatchEvent(new Event('offline'));
       for (let i=0;i<30;i++) window.dispatchEvent(new Event('online'));
    """)
    wait("window.syncCalls.length >= 9 && q('#sync-status').hidden")
    assert js("return syncCalls.length===9 && syncCalls.every(pair=>pair[1]==='GET')")
    print("Resume stress passed: 30 online signals, 9 reads, zero writes")
    wait("!q('#clock-advance-day').disabled")
    js("window.startDay = q('#clock-date').textContent; q('#clock-advance-day').click()")
    wait("!q('#clock-advance-day').disabled && q('#clock-date').textContent !== window.startDay")
    assert js("return syncCalls.filter(pair=>pair[1]==='POST').length===1")
    for section in ("catalog", "payments", "account", "profile-panel"):
        js(f"q('[data-section={section}]').click()")
        wait(f"q('#{section}').contains(document.activeElement)")
    assert js("return q('#profile-panel').open && !location.hash")
    wait("!q('#tg-settings').hidden")
    assert js("""
        return q('#profile-panel summary').nextElementSibling === q('#tg-settings')
          && q('#tg-pair').hidden && q('#tg-unpair').hidden
          && q('#tg-status').textContent.includes('недоступна');
    """)
    print("Mini App navigation and catalogue passed at 8 widths from 320 to 700px")
    js("""
       q('#profile-alias').value='Demo';
       q('#profile-form [name=income]').value='90000';
       q('#profile-form [name=monthly_expenses]').value='35000';
       q('#profile-form [name=existing_obligations]').value='10000';
       q('#profile-consent').click();
       q('#profile-save').click();
    """)
    wait("!q('#profile-delete').hidden && q('#user-name').textContent==='Demo'")
    js("""
       q('#profile-use').click();
       if (q('#selected-product-id').value !== 'headphones') throw Error('lost selection');
       q('#application-form button[type=submit]').click();
    """)
    wait("q('#decision-card .explanation') && document.querySelectorAll('#installments-list button').length===4")
    js("q('#installments-list button').click()")
    wait("!q('#fund-payment').hidden && q('#payment-message').textContent.includes('Недостаточно')")
    js("q('#fund-payment').click()")
    wait("q('#topup-form [name=amount]').value==='2000.00' && !q('#return-to-payments').hidden")
    assert js("return !q('#transactions-list article') && document.activeElement===q('#topup-form input')")
    js("q('#topup-form input').value='8000'; q('#topup-form button').click()")
    wait("q('#transactions-list .data-row') && !q('#topup-form button').disabled")
    js("q('#return-to-payments').click()")
    assert js("return document.activeElement===q('#schedule-title') && document.querySelectorAll('#installments-list button').length===4")
    for remaining in [3, 2, 1, 0]:
        js("q('#installments-list button').click()")
        wait("document.querySelectorAll('#installments-list button').length===" + str(remaining))
        wait("document.querySelectorAll('#transactions-list .data-row').length===" + str(5 - remaining))
    wait("q('#wallet-balance').textContent.trim().startsWith('0,00')")
    wait("q('#payment-message').textContent.includes('Платёж обработан')")
    wait("!q('#application-form button[type=submit]').disabled")
    js("""
       [...document.querySelectorAll('.product-card')].find(
         card => card.textContent.includes('Монитор')
       ).querySelector('.pick-button').click();
       q('#application-form button[type=submit]').click();
    """)
    wait("q('#decision-card .declined') && q('#decision-card button')")
    js("q('#decision-card button').click()")
    wait("q('#decision-card .pick-button')")
    assert js("""
        return document.querySelectorAll('#decision-card .pick-button').length <= 3 &&
          q('#decision-card').textContent.includes('Шаблон SplitLab') &&
          !q('#decision-card .pick-button').textContent.includes('Монитор');
    """)
    js("q('#decision-card .pick-button').click()")
    wait("q('#selected-product-id').value !== 'monitor' && !q('#decision-card .status-pill')")
    assert js("return document.querySelectorAll('#orders-list article').length === 1")
    print("Price rejection, filtered alternatives and explicit resubmission passed")
    # Five existing operations plus 16 small top-ups force a second ledger page.
    for index in range(16):
        js("q('#topup-form [name=amount]').value='1'; q('#topup-form button').click()")
        wait("!q('#topup-form button').disabled && !q('#topup-form [name=amount]').value")
    wait("q('#transactions-list nav button:last-child')")
    for selector, count in [("last", 1), ("first", 20)]:
        js(f"q('#transactions-list nav button:{selector}-child').focus()")
        call(base + "/actions", {"actions": [{
            "type": "key", "id": "keyboard", "actions": [
                {"type": "keyDown", "value": "\ue007"}, {"type": "keyUp", "value": "\ue007"},
            ],
        }]})
        wait(f"document.querySelectorAll('#transactions-list article').length==={count} "
             "&& document.activeElement===q('#transactions-list')")
    print("Chrome keyboard navigation passed on 21 real wallet entries")
    js("q('#logout-button').click()")
    wait("q('#workspace').hidden && !q('#profile-alias').value")
    assert js("return q('#mini-nav').offsetWidth === 0")

    def reopen(target):
        call(base + "/url", {"url": "http://127.0.0.1:8011/?source=telegram&" + target})
        js("""
           q('#login-form [name=username]').value='browser_demo';
           q('#login-form [name=password]').value='browser fixture password';
           q('#login-form button').click();
        """)

    reopen("section=payments")
    wait("q('#payments').contains(document.activeElement) && !q('#installments-list button')")
    assert js("return !location.search.includes('section=') && !q('#selected-product-id').value")
    reopen("product=unavailable-item")
    wait("q('#catalog-message').textContent.includes('недоступен')")
    assert js("return !q('#selected-product-id').value && q('#catalog').contains(document.activeElement)")
    print("Telegram payments and unavailable product recovery passed")
    print("Chrome and real API passed: registration, profile, top-up, order, four payments, logout")


if __name__ == "__main__":
    driver = shutil.which("chromedriver") or os.path.join(os.environ["CHROMEWEBDRIVER"], "chromedriver")
    process = subprocess.Popen([driver, "--port=9515"])
    try:
        test_browser()
    finally:
        process.terminate()
        process.wait(timeout=10)
