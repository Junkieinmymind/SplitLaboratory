"""Exercise the actual profile UI in Chrome against deterministic offline responses."""

import re
from pathlib import Path
from shutil import which
from subprocess import run
from tempfile import TemporaryDirectory

STATIC = Path(__file__).resolve().parents[1] / "src" / "splitlab" / "static"
SCENARIO = """
(async () => {
  const account = { username: 'demo', display_name: 'Demo', version: 1, profile: null };
  window.fetch = async (url, options) => {
    const data = JSON.parse(options.body || '{}');
    if (url.endsWith('/users/me')) {
      Object.assign(account, data, {version:account.version + 1});
      if (data.profile_storage_consent === false) account.profile = null;
    }
    if (url.endsWith('/clock/me')) return {ok:true,json:async()=>({today:'2026-12-17',version:1})};
    if (url.endsWith('/users/me/telegram')) return {ok:true,json:async()=>({linked:false})};
    const result = url.includes('/users/me') || url.endsWith('/auth/me') ? account :
      url.endsWith('/wallets/me') ? {balance:'0.00'} : {items:[],total:0};
    return {ok:true, json:async () => result};
  };
  const check = (ok, step) => {if (!ok) throw Error(step)};
  const defaultFetch = window.fetch;
  check(kopecks('20.01') === 2001 && kopecks('0.01') === 1 && kopecks('1e3') === null, 'minor units');
  let linked = false, fail = true;
  window.confirm = () => true;
  window.fetch = async (url, options) => {
    if (url.endsWith('/auth/telegram')) {
      return {ok:false, status:400, json:async () => ({error:{code:'TELEGRAM_NOT_LINKED'}})};
    }
    if (!url.endsWith('/users/me/telegram')) return defaultFetch(url, options);
    if (fail) throw Error('offline');
    if (options.method === 'POST') linked = true;
    if (options.method === 'DELETE') linked = false;
    return {ok:true, json:async () => ({linked})};
  };
  launchData = 'synthetic-only';
  byId('tg-login').hidden = false;
  await telegramAction('login');
  check(byId('tg-login').hidden, 'unlinked Telegram login cannot loop');
  check(launchData && byId('auth-message').textContent.includes('не привязан'), 'login fallback');
  await enterWorkspace('offline');
  check(!byId('tg-retry').hidden && byId('tg-unpair').hidden, 'link status network failure');
  fail = false;
  await loadTelegram();
  check(!byId('tg-pair').hidden && byId('tg-unpair').hidden, 'unlinked actions');
  await telegramAction('pair');
  check(!launchData && linked && byId('tg-pair').hidden && !byId('tg-unpair').hidden, 'link');
  await telegramAction('unpair');
  check(!linked && byId('tg-unpair').hidden && byId('tg-pair').hidden, 'unlink');
  window.fetch = defaultFetch;
  byId('profile-panel').open = true;
  byId('profile-alias').value = 'Test';
  const income = byId('profile-income');
  income.value = '90000.50';
  byId('profile-monthly-expenses').value = '35000';
  byId('profile-existing-obligations').value = '10000';
  await updateProfile(false);
  check(account.version === 1 && !account.profile, 'consent');
  byId('profile-consent').click();
  await updateProfile(false);
  check(account.profile.income === '90000.50', 'save');
  await loadProfile();
  check(income.value === '90000.50' && !byId('profile-consent').checked, 'reload');
  byId('profile-use').click();
  check(byId('application-form').elements.namedItem('income').value === '90000.50', 'reuse');
  renderDecision({decision:{status:'approved',limit:'10100.00'},explanation:'Test reason'});
  check(document.querySelector('.explanation').textContent === 'Test reason', 'explanation');
  const decisionCard = byId('decision-card');
  check(decisionCard.textContent.includes('Шаблон SplitLab'), 'template label');
  renderDecision({decision:{status:'rejected',limit:'10100.00',reason_code:'OVERDUE_ACTIVE'}});
  check(!decisionCard.querySelector('button'), 'no alternatives during overdue');
  const reasonText = () => decisionCard.querySelector('.decision-reason')?.textContent || '';
  check(reasonText().includes('просроченный взнос') && reasonText().includes('лимит может снизиться'), 'overdue explained');
  const approved = {status:'approved',limit:'10100.00'};
  check(decisionReason(approved,'10100.00')==='Цена равна лимиту.', 'equal price');
  check(decisionReason(approved,'10099.99').includes('0,01'), 'one kopeck below');
  check(!decisionReason(approved,undefined), 'missing price');
  check(decisionReason({status:'rejected',limit:'0.00',reason_code:'limit_below_minimum'},'18000.00').includes('минимального'), 'minimum before price');
  check(decisionReason({status:'rejected',limit:'0.00',reason_code:'OVERDUE_ACTIVE'},'18000.00').includes('просроченный'), 'overdue before price');
  renderDecision({decision:{status:'rejected',limit:'10100.00',reason_code:'requested_amount_exceeds_limit'},
    explanation_source:'llm', application:{product_id:'monitor', price:'18000.00'}});
  check(decisionCard.textContent.includes('GigaChat'), 'model label');
  check(reasonText().includes('выше лимита') && reasonText().replace(/[^0-9]/g,'')==='790000', 'model price gap');
  const suggestions = decisionCard.querySelector('button');
  let fetchCount = 0;
  window.fetch = async (url, opts) => {
    fetchCount++;
    check(url.includes('price_max=10100.00') && !opts.body, 'budget filter');
    if (fetchCount === 1) throw Error('offline');
    return {ok:true,json:async () => ({items:[
      {is_active:true,product_id:'headphones',name:'Наушники',price:'8000.00'},
      {is_active:false,product_id:'hidden',price:'1000.00'},
      {is_active:true,product_id:'expensive',price:'10100.01'}]})};
  };
  suggestions.click();
  for (let i=0;i<20;i++) await Promise.resolve();
  check(!suggestions.disabled && decisionCard.querySelector('.error'), 'retry suggestions');
  suggestions.click();
  for (let i=0;i<20;i++) await Promise.resolve();
  check(decisionCard.querySelectorAll('.pick-button').length === 1, 'filtered recommendations');
  decisionCard.querySelector('.pick-button').click();
  check(byId('selected-product-id').value === 'headphones' && fetchCount === 2, 'no auto-order');
  window.fetch = defaultFetch;
  // L1: draft typed after GET started, consent-only edits, explicit conflict resolution.
  const alias = byId('profile-alias');
  const reload = byId('profile-reload');
  const consent = byId('profile-consent');
  const delayedProfile = () => {
    let finish;
    const remote = JSON.parse(JSON.stringify(account));
    window.fetch = () => new Promise(resolve => {
      finish = () => resolve({ok:true,json:async()=>remote});
    });
    const read = loadProfile(true);
    window.fetch = defaultFetch;
    return async () => { finish(); await read; };
  };
  account.display_name = 'Remote';
  account.version++;
  const finishProfile = delayedProfile();
  check(!alias.disabled, 'can edit while background request is pending');
  alias.value = 'Draft';
  await finishProfile();
  check(alias.value === 'Draft' && byId('profile-save').disabled &&
    byId('profile-message').textContent.includes('другом окне'), 'draft created in flight');
  window.confirm = () => false;
  reload.click();
  check(alias.value === 'Draft', 'reload cancelled');
  window.confirm = () => true;
  await loadProfile();
  check(alias.value === 'Remote' && !byId('profile-save').disabled, 'reload confirmed');
  account.version++;
  consent.click();
  await loadProfile(true);
  check(consent.checked && byId('profile-save').disabled, 'preserve consent draft');
  await loadProfile();
  income.value = '12345';
  account.version++;
  await loadProfile(true);
  check(income.value === '12345', 'preserve amount draft');
  await loadProfile();
  account.version++;
  account.display_name = 'Old';
  const finishOlder = delayedProfile();
  account.version++;
  account.display_name = 'Newest';
  await loadProfile(true);
  await finishOlder();
  check(alias.value === 'Newest', 'ignore stale profile');
  await updateProfile(true);
  check(!income.value && !account.profile, 'revoke');
  const fixture = window.fetch;
  let count = 0, rejectPage = false, release;
  window.fetch = async (url, options) => {
    if (url.endsWith('/wallets/me/topup')) {
      count++;
      return {ok:true, json:async () => ({transaction:{amount:'5.00'}})};
    }
    const tx = url.includes('/transactions?');
    if (!tx && !url.includes('/installments?')) return fixture(url, options);
    const params = new URL(url, 'https://demo.invalid').searchParams;
    const page = Number(params.get('page')), size = Number(params.get('page_size'));
    check(size === (tx ? 20 : 100), 'page size');
    if (page === 2 && rejectPage) throw Error('offline');
    const start = (page - 1) * size;
    const items = Array.from({length:Math.min(size, Math.max(0, count - start))}, (_, i) =>
      ({kind:'topup', amount:String(start+i+1), created_at:'2032-01-01', status:'pending',
        sequence_no:1, due_date:'2032-01-01', installment_id:String(start+i+1)}));
    return {ok:true, json:async () => ({items,page,page_size:size,total:count})};
  };
  const settle = async () => {for (let i=0;i<32;i++) await Promise.resolve()};
  const beforeStress = window.fetch;
  const delayedWallets = [];
  window.fetch = url => new Promise(resolve => delayedWallets.push(value =>
    resolve({ok:true,json:async () => ({balance:value})})));
  const reads = Array.from({length:50}, () => loadWallet());
  for (let i=49; i>=0; i--) {
    delayedWallets[i](String(i)+'.00');
    await reads[i];
  }
  check(byId('wallet-balance').textContent===rubles('49.00'), 'latest wallet wins');
  let slowLink;
  window.fetch = () => new Promise(resolve => { slowLink = resolve; });
  const slowCheck = loadTelegram();
  window.fetch = async () => ({ok:true,json:async () => ({linked:true})});
  await loadTelegram();
  slowLink({ok:true,json:async () => ({linked:false})});
  await slowCheck;
  check(!byId('tg-unpair').hidden, 'ignore stale link status');
  const ids = ['books','monitor','headphones','backpack','keyboard','constructor','unknown'];
  for (let i=0; i<35; i++) {
    ids.push(ids.shift());
    catalog = ids.map(id=>({product_id:id, name:id, price:'15.00', category:'Demo'}));
    renderProducts();
    for (const card of byId('products').children) {
      const id = card.dataset.productId;
      const symbol = ['unknown','constructor'].includes(id) ? 'box' : id;
      check(card.querySelector('use').getAttribute('href')==='#art-'+symbol && byId('art-'+symbol), 'catalogue art');
    }
  }
  window.fetch = beforeStress;
  selectProduct({product_id:'books',name:'Книги',price:'12.00'});
  window.fetch = async () => ({ok:true,json:async () => ({
    items:[{product_id:'books',name:'Книги',price:'12.01',is_active:true}], total:1
  })});
  await loadProducts();
  check(!byId('selected-product-id').value && byId('application-message').textContent.includes('Цена'), 'stale price');
  window.fetch = beforeStress;
  const previousFetch = window.fetch;
  const amountInput = byId('topup-form').elements.namedItem('amount');
  let available = '19.99';
  window.fetch = async url => {
    check(url.endsWith('/wallets/me'), 'no automatic payment');
    if (!available) throw Error('offline');
    return {ok:true,json:async () => ({balance:available})};
  };
  const fundingCheck = async () => {
    fundingTarget = {amount:'20.00'};
    fundPayment.hidden = false;
    fundPayment.click();
    await settle();
  };
  await fundingCheck();
  check(amountInput.value==='0.01' && !returnToPayments.hidden, 'one kopeck gap');
  amountInput.value = '12.34';
  await fundingCheck();
  check(amountInput.value==='12.34', 'keep manual topup');
  amountInput.value = '';
  available = null;
  await fundingCheck();
  check(!fundPayment.hidden && !amountInput.value && !fundPayment.disabled, 'retry after offline');
  available = '20.00';
  await fundingCheck();
  check(fundPayment.hidden && !amountInput.value && byId('payment-message').textContent.includes('уже хватает'), 'balance changed');
  resetPaymentHelp();
  window.fetch = previousFetch;
  for (const [id, load, size] of [
    ['installments-list',loadInstallments,100], ['transactions-list',loadTransactions,20]
  ]) {
    const list = byId(id);
    const next = () => list.querySelector('nav button:last-child');
    count = 0;
    await load(1);
    check(list.querySelector('.empty-state') && !next(), id+' empty');
    count = size;
    await load(1);
    check(list.querySelectorAll('article').length===size && !next(), id+' exact');
    count++;
    await load(1);
    next().focus();
    check(document.activeElement===next() && next().type==='button', id+' focus');
    rejectPage=true;
    next().click();
    await settle();
    check(list.querySelector('[role=alert]').textContent && list.querySelectorAll('article').length===size, id+' failed page');
    rejectPage=false;
    next().click();
    await settle();
    check(next().disabled && list.querySelectorAll('article').length===1 && document.activeElement===list,id+' last page');
    if (size===100) check(list.querySelector('article button:not(:disabled)').textContent==='Оплатить','payment');
    list.querySelector('nav button').click();
    await settle();
    check(!next().disabled && list.querySelectorAll('article').length===size,id+' back');
    const normal = window.fetch;
    window.fetch = (...args) => new Promise(resolve => { release = () => resolve(normal(...args)) });
    const slow = load(2);
    window.fetch = normal;
    await load(1);
    release();
    await slow;
    check(!next().disabled,id+' stale page');
  }
  await loadTransactions(2);
  byId('topup-form').elements.namedItem('amount').value = '5.00';
  byId('topup-form').requestSubmit();
  await settle();
  check(byId('transactions-list').querySelectorAll('article').length===20,'top-up returns to first');
  check(byId('pilot-panel').hidden, 'analytics hidden for user');
  const metrics = {registrations:1,applications:2,approved:1,rejected:1,orders:1,completed_orders:1,payments:4,paid_late:1};
  const empty = Object.fromEntries(Object.keys(metrics).map(key => [key,0]));
  const report = {from:'2026-01-01',through:'2026-01-07',totals:metrics,approval_percent:50,
    completion_percent:100,on_time_percent:75,days:Array.from({length:7},(_,i) =>
      ({date:'2026-01-0'+(i+1), ...(i===6 ? metrics : empty)}))};
  const oldFetch = window.fetch;
  let unavailable = false;
  window.fetch = async (url, opts) => {
    if(url.endsWith('/admin/analytics')){
      if(unavailable) throw Error('offline');
      return {ok:true,json:async()=>report};
    }
    if(url.endsWith('/users/me/summary')) return {ok:true,json:async()=>({
      total:4,paid:3,paid_late:1,paid_on_time:2,on_time_percent:67,paid_amount:'6000.00',
      next_due:'2026-01-08',next_total:'2000.00',overdue:0,outstanding:'2000.00'
    })};
    return oldFetch(url,opts);
  };
  currentUser = {...currentUser,role:'admin'};
  await loadSummary();
  check(byId('payment-summary').textContent.includes('2 из 3 · 67%') &&
    byId('payment-summary').querySelector('progress').value===3,'personal history');
  check(!byId('pilot-panel').hidden,'admin analytics');
  byId('pilot-panel').open = true;
  await loadPilot();
  check(byId('pilot-report').querySelectorAll('tbody tr').length===8,'weekly table');
  check(byId('pilot-report').textContent.includes('75%'),'on time');
  check(pilotCsv(report).split(String.fromCharCode(10)).length===8,'seven days of CSV');
  unavailable = true;
  await loadPilot();
  check(!byId('pilot-report').textContent && !byId('pilot-refresh').disabled,'retry report');
  unavailable = false;
  await loadPilot();
  check(byId('pilot-report').textContent.includes('75%'),'report restored');
  byId('logout-button').click();
  check(!byId('profile-alias').value, 'logout');
  check(!byId('pilot-report').textContent && byId('pilot-panel').hidden,'clear report');
  rememberToken('fixture');
  accessToken = null;
  launchData = 'new-launch';
  byId('tg-login').hidden = false;
  window.fetch = async () => ({ok:false,status:503,json:async()=>({})});
  await restoreSession();
  check(!accessToken && readStoredToken()==='fixture' && !byId('session-recovery').hidden, 'transient auth outage');
  check(byId('workspace').hidden && !byId('auth-section').inert, 'no unverified workspace');
  window.fetch = defaultFetch;
  await restoreSession();
  check(!byId('workspace').hidden && byId('session-recovery').hidden, 'session recovered');
  byId('logout-button').click();
  check(!readStoredToken(), 'logout removes tab token');
  rememberToken('expired');
  accessToken = null;
  launchData = 'fresh-launch';
  byId('tg-login').hidden = false;
  window.fetch = async () => ({ok:false,status:401,json:async()=>({})});
  await restoreSession();
  check(!readStoredToken() && byId('workspace').hidden && byId('session-recovery').hidden, 'expired token removed');
  check(launchData==='fresh-launch' && !byId('tg-login').hidden, 'fresh Telegram launch preserved');
  // Silent auto-login on Mini App reopen.
  rememberToken(null);
  accessToken = null;
  telegramUnavailable = false;
  launchData = 'reopen-launch';
  byId('tg-login').hidden = byId('tg-login-hint').hidden = false;
  window.fetch = async (url, options) => {
    if (url.endsWith('/auth/telegram')) {
      return {ok:true, json:async () => ({access_token:'tg-jwt'})};
    }
    return defaultFetch(url, options);
  };
  await restoreSession();
  check(!byId('workspace').hidden && readStoredToken()==='tg-jwt' && !launchData, 'silent telegram auto-login');
  byId('logout-button').click();
  // Silent auto-login when Telegram is not linked yet.
  rememberToken(null);
  accessToken = null;
  telegramUnavailable = false;
  launchData = 'unlinked-launch';
  byId('tg-login').hidden = byId('tg-login-hint').hidden = false;
  window.fetch = async (url) => {
    if (url.endsWith('/auth/telegram')) {
      return {ok:false, status:400, json:async () => ({error:{code:'TELEGRAM_NOT_LINKED'}})};
    }
    throw Error('unexpected fetch ' + url);
  };
  await restoreSession();
  check(byId('workspace').hidden && byId('tg-login').hidden && launchData==='unlinked-launch', 'auto-login unlinked fallback');
  check(!byId('auth-message').classList.contains('error'), 'auto-login unlinked is not an error');
  // Transient /auth/me 503 after successful /auth/telegram keeps token for recovery.
  rememberToken(null);
  accessToken = null;
  telegramUnavailable = false;
  launchData = 'consumed-launch';
  byId('tg-login').hidden = byId('tg-login-hint').hidden = false;
  window.fetch = async (url) => {
    if (url.endsWith('/auth/telegram')) {
      return {ok:true, json:async () => ({access_token:'tg-recovery-jwt'})};
    }
    if (url.endsWith('/auth/me')) {
      return {ok:false, status:503, json:async () => ({})};
    }
    throw Error('unexpected fetch ' + url);
  };
  await restoreSession();
  check(!launchData && accessToken===null && readStoredToken()==='tg-recovery-jwt', 'telegram token saved on transient /auth/me failure');
  check(byId('workspace').hidden && !byId('session-recovery').hidden && !byId('auth-section').inert, 'telegram recovery ui shown');
  window.fetch = defaultFetch;
  await restoreSession();
  check(!byId('workspace').hidden && byId('session-recovery').hidden, 'telegram session recovered');
  byId('logout-button').click();
  // TELEGRAM_DISABLED (404) hides login controls and clears launchData.
  rememberToken(null);
  accessToken = null;
  telegramUnavailable = false;
  launchData = 'disabled-launch';
  byId('tg-login').hidden = byId('tg-login-hint').hidden = false;
  window.fetch = async () => ({ok:false, status:404, json:async () => ({error:{code:'TELEGRAM_DISABLED'}})});
  await restoreSession();
  check(telegramUnavailable && !launchData && byId('tg-login').hidden && byId('tg-login-hint').hidden, 'telegram disabled hides launch ui');
  document.body.textContent = 'PROFILE_OK';
})().catch(error => {document.body.textContent = 'ERROR ' + error.message});
"""


def main():
    chrome = which("google-chrome") or which("chromium")
    if not chrome:
        raise SystemExit("Install Chrome or Chromium to run this optional UI smoke test")
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    page = page.replace('/static/styles.css', (STATIC / "styles.css").as_uri())
    page = page.replace('<script src="/static/app.js" defer></script>',
                        f'<script src="{(STATIC / "app.js").as_uri()}"></script><script>{SCENARIO}</script>')
    with TemporaryDirectory() as folder:
        path = Path(folder) / "index.html"
        path.write_text(page, encoding="utf-8")
        result = run([chrome, "--headless", "--no-sandbox", "--disable-background-networking",
                      "--window-size=375,812", f"--user-data-dir={folder}/chrome",
                      "--disable-dev-shm-usage", "--no-first-run", "--dump-dom", path.as_uri()],
                     capture_output=True, text=True, timeout=60, check=True)
        if not re.search(r"<body\b[^>]*>\s*PROFILE_OK\s*</body>", result.stdout):
            raise SystemExit("Profile smoke failed: " + result.stdout[-240:])
        print("Profile and pagination smoke passed with mocked API")


if __name__ == "__main__":
    main()
