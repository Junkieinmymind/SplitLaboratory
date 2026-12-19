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
    wait("telegramUnavailable && q('#sync-status').hidden")
    js("""
       window.syncCalls = [];
       const previous = window.fetch;
       window.fetch = (url, opts) => { window.syncCalls.push([url,opts.method || 'GET']); return previous(url, opts); };
       window.dispatchEvent(new Event('offline'));
       for (let i=0;i<30;i++) window.dispatchEvent(new Event('online'));
    """)
    wait("window.syncCalls.length >= 10 && q('#sync-status').hidden")
    assert js("return syncCalls.length===10 && syncCalls.every(pair=>pair[1]==='GET')")
    assert js("return syncCalls.filter(pair=>pair[0].endsWith('/products/custom')).length===1")
    print("Resume stress passed: 30 online signals, 10 reads, zero writes")
    assert js("return syncCalls.filter(pair=>pair[0].endsWith('/users/me/profile')).length===1")
    # L2: finish a delayed real request after going offline. The next profile GET fails.
    js("""
       window.realFetch = window.fetch;
       window.fetch = async (url, opts) => {
         const response = await realFetch(url, opts);
         if (url.endsWith('/wallets/me')) await new Promise(resolve=>{window.releaseWallet=resolve});
         return response;
       };
       window.oldDone = false;
       refreshWorkspace(true).then(()=>{window.oldDone=true});
    """)
    wait("typeof window.releaseWallet==='function'")
    js("window.dispatchEvent(new Event('offline')); releaseWallet()")
    wait("window.oldDone")
    assert js("return !q('#sync-status').hidden && q('#sync-status').textContent.includes('Нет сети')")
    js("""
       window.fetch = (url, opts) => url.endsWith('/users/me/profile')
         ? Promise.resolve(new Response('{}',{status:503})) : realFetch(url,opts);
       window.dispatchEvent(new Event('online'));
    """)
    wait("!q('#sync-status').hidden && q('#sync-status').textContent.includes('устареть')")
    js("window.fetch=realFetch; q('#refresh-button').click()")
    wait("q('#sync-status').hidden")
    assert js("return syncCalls.every(pair=>pair[1]==='GET')")
    print("E6 passed: offline warning survived delayed read and 503, cleared on successful retry")
    wait("!q('#clock-advance-day').disabled")
    js("window.startDay = q('#clock-date').textContent; q('#clock-advance-day').click()")
    wait("!q('#clock-advance-day').disabled && q('#clock-date').textContent !== window.startDay")
    assert js("return syncCalls.filter(pair=>pair[1]==='POST').length===1")
    for section in ("catalog", "payments", "account", "profile-panel"):
        js(f"q('[data-section={section}]').click()")
        wait(f"q('#{section}').contains(document.activeElement)")
    assert js("return q('#profile-panel').open && !location.hash")
    wait("q('#tg-settings').hidden")
    assert js("""
        return q('#profile-panel summary').nextElementSibling === q('#tg-settings')
          && q('#tg-pair').hidden && q('#tg-unpair').hidden && q('#tg-retry').hidden;
    """)
    js("""
       window.tgCalls = 0;
       window.beforeTgRefresh = window.fetch;
       window.fetch = (url, opts) => {
         if (String(url).endsWith('/users/me/telegram')) window.tgCalls++;
         return window.beforeTgRefresh(url, opts);
       };
       refreshWorkspace(true).then(() => { window.tgRefreshDone = true; });
    """)
    wait("window.tgRefreshDone")
    assert js("return window.tgCalls === 0 && q('#tg-settings').hidden")
    js("window.fetch = window.beforeTgRefresh; delete window.beforeTgRefresh")
    print("Mini App navigation and hidden unavailable Telegram card passed at 8 widths")
    js("""
       q('#profile-alias').value='Demo';
       q('#profile-income').value='90000';
       q('#profile-monthly-expenses').value='35000';
       q('#profile-existing-obligations').value='10000';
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
    assert js("return q('#decision-card .decision-reason').textContent.includes('ниже лимита')")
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
    wait("q('#decision-card .danger-action') && q('#decision-card .danger-action').disabled")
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
    assert js("return q('#decision-card .decision-reason').textContent.includes('выше лимита')")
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
    wait("document.querySelectorAll('.installment-archive article').length===4")
    js("""
       q('#custom-product-panel').open = true;
       q('#custom-product-form [name=name]').value='Учебный набор';
       q('#custom-product-form [name=price]').value='1000.01';
       q('#custom-product-form button').click();
    """)
    wait("q('#selected-product-id').dataset.custom==='1'")
    js("q('#application-form button[type=submit]').click()")
    wait("q('#orders-list .inline-editor') && !q('#application-form button[type=submit]').disabled")
    js("""
       q('#orders-list .inline-editor').open = true;
       q('#orders-list [name=interval_days]').value='14';
       q('.installment-archive').open=true;
       window.refreshedDraft=false;
       refreshWorkspace(true).then(()=>{window.refreshedDraft=true});
    """)
    wait("window.refreshedDraft")
    assert js("return q('.installment-archive').open && q('#orders-list .inline-editor').open && q('#orders-list [name=interval_days]').value==='14'")
    js("""
       q('#orders-list .inline-form button').click();
    """)
    wait("q('#orders-list').textContent.includes('интервал 14 дн.')")
    js("""
       const confirmDialog = window.confirm;
       window.confirm = () => true;
       q('#orders-list .danger-action:not(:disabled)').click();
       window.confirm = confirmDialog;
    """)
    wait("document.querySelectorAll('#orders-list article').length===1 && !q('#installments-list button')")
    assert js("return q('#orders-list .danger-action').disabled")
    print("Custom product, interval change, deletion and paid archive passed")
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
    js("q('#logout-button').click()")
    reopen("product=unavailable-item")
    wait("q('#catalog-message').textContent.includes('недоступен')")
    assert js("return !q('#selected-product-id').value && q('#catalog').contains(document.activeElement)")
    print("Telegram payments and unavailable product recovery passed")
    print("Chrome and real API passed: registration, profile, top-up, order, four payments, logout")


    origin = "http://127.0.0.1:8011/"
    mini = call(base + "/window")

    def activate(handle):
        call(base + "/window", {"handle": handle})
        wait("document.visibilityState==='visible'")

    def enter(path, form):
        call(base + "/url", {"url": origin + path})
        if form == "register":
            js("q('#show-register').click()")
        js(f"""
           q('#{form}-form [name=username]').value='sync_tabs';
           q('#{form}-form [name=password]').value='synthetic tabs password';
           q('#{form}-form button').click();
        """)
        wait("!q('#workspace').hidden && q('.pick-button') && !q('#profile-save').disabled && !q('#clock-advance-day').disabled")

    # Finish the previous browser_demo scenario before registering a separate account.
    js("q('#logout-button').click()")
    wait("q('#workspace').hidden")
    enter("?source=telegram", "register")
    web = call(base + "/window/new", {"type": "tab"})["handle"]
    activate(web)
    enter("", "login")
    js("""
       q('#profile-alias').value='First';
       q('#profile-income').value='90000';
       q('#profile-monthly-expenses').value='35000';
       q('#profile-existing-obligations').value='10000';
       q('#profile-consent').click();
       q('#profile-save').click();
    """)
    wait("q('#user-name').textContent==='First'")
    activate(mini)
    wait("q('#profile-alias').value==='First' && Number(q('#profile-income').value)===90000")
    js("q('#profile-alias').value='Draft'")
    activate(web)
    js("q('#profile-alias').value='Second'; q('#profile-save').click()")
    wait("q('#user-name').textContent==='Second'")
    activate(mini)
    wait("q('#profile-state').textContent.includes('новая версия')")
    assert js("return q('#profile-alias').value==='Draft' && q('#profile-save').disabled")
    js("window.confirm=()=>true; q('#profile-reload').click()")
    wait("q('#profile-alias').value==='Second' && !q('#profile-save').disabled")
    print("E3 passed: two tabs, financial profile, alias conflict and explicit reload")

    activate(web)
    js("q('#topup-form input').value='8000'; q('#topup-form button').click()")
    credited = "q('#wallet-balance').textContent.replace(/[^0-9]/g,'')==='800000' && document.querySelectorAll('#transactions-list article').length===1"
    wait(credited)
    activate(mini)
    wait(credited)
    js("""
       q('[data-product-id=headphones] .pick-button').click();
       q('#profile-use').click();
       q('#application-form button[type=submit]').click();
    """)
    order = "document.querySelectorAll('#orders-list article').length===1"
    unpaid = order + " && document.querySelectorAll('#installments-list button').length===4"
    wait(unpaid)
    activate(web)
    wait(unpaid)
    js("q('#installments-list button').click()")
    paid = (order + " && document.querySelectorAll('#installments-list button').length===3"
            " && document.querySelectorAll('#transactions-list article').length===2"
            " && q('#wallet-balance').textContent.replace(/[^0-9]/g,'')==='600000'")
    wait(paid)
    activate(mini)
    wait(paid)
    call(base + "/refresh", {})
    wait("!q('#workspace').hidden")
    wait(paid + " && q('#profile-alias').value==='Second'")
    print("E4/E5/E7 passed: one order, four installments, one paid, two ledger entries after login")

if __name__ == "__main__":
    driver = shutil.which("chromedriver") or os.path.join(os.environ["CHROMEWEBDRIVER"], "chromedriver")
    process = subprocess.Popen([driver, "--port=9515"])
    try:
        test_browser()
    finally:
        process.terminate()
        process.wait(timeout=10)
