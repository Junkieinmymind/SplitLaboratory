"""Exercise the actual profile UI in Chrome against deterministic offline responses."""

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
    const result = url.includes('/users/me') || url.endsWith('/auth/me') ? account :
      url.endsWith('/wallets/me') ? {balance:'0.00'} : {items:[],total:0};
    return {ok:true, json:async () => result};
  };
  const check = (ok, step) => {if (!ok) throw Error(step)};
  await enterWorkspace('offline');
  byId('profile-panel').open = true;
  byId('profile-alias').value = 'Test';
  const income = profileForm.elements.namedItem('income');
  income.value = '90000.50';
  profileForm.elements.namedItem('monthly_expenses').value = '35000';
  profileForm.elements.namedItem('existing_obligations').value = '10000';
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
  await updateProfile(true);
  check(!income.value && !account.profile, 'revoke');
  byId('logout-button').click();
  check(!byId('profile-alias').value, 'logout');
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
        if "<body>PROFILE_OK" not in result.stdout:
            raise SystemExit("Profile smoke failed: " + result.stdout[-240:])
        print("Profile UI smoke passed with mocked API")


if __name__ == "__main__":
    main()
