/* SplitLab frontend: API-first. Only the short-lived auth token is kept in
   sessionStorage for reloads in this tab; no financial data is persisted. */
const API = "/api/v1";
const TOKEN_KEY = "splitlab.accessToken";
const byId = (id) => document.getElementById(id);
const rubles = (value) => new Intl.NumberFormat("ru-RU", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2
}).format(Number(value)) + " ₽";
const formatDateRu = (value) => {
  if (!value) return "—";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value));
  if (match) return match[3] + "." + match[2] + "." + match[1];
  const parsed = new Date(value);
  return Number.isFinite(parsed.getTime()) ? parsed.toLocaleDateString("ru-RU") : String(value);
};
const formatDateTimeRu = (value) => {
  const parsed = new Date(value);
  return Number.isFinite(parsed.getTime())
    ? parsed.toLocaleString("ru-RU", {
      day: "2-digit", month: "2-digit", year: "numeric",
      hour: "2-digit", minute: "2-digit"
    })
    : String(value || "—");
};
const formatMultiplier = (value) => {
  const number = Number(value);
  return Number.isFinite(number)
    ? "×" + number.toLocaleString("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : "—";
};
const channelLabel = (value) => ({ inapp: "В приложении", telegram: "Telegram" })[value] || value || "—";
const node = (tag, className, text) => {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
};
let accessToken = null;
let currentUser = null;
let clockState = null;
let clockBusy = false;
let clockSessionGeneration = 0;
let catalog = [];
let telegramUnavailable = false;
let customCatalog = [];
const paymentKeys = new Map();
let topupRetry = null;
let applicationRetry = null;
const lists = new Map();

function readStoredToken() {
  try { return sessionStorage.getItem(TOKEN_KEY); } catch { return null; }
}
function rememberToken(token) {
  accessToken = token || null;
  try {
    if (accessToken) sessionStorage.setItem(TOKEN_KEY, accessToken);
    else sessionStorage.removeItem(TOKEN_KEY);
  } catch { /* Storage can be unavailable in private mode; in-memory session still works. */ }
}

class ApiError extends Error {
  constructor(status, code, message) {
    super(message || "Не удалось выполнить запрос.");
    this.status = status;
    this.code = code || "REQUEST_ERROR";
  }
}

async function request(path, options = {}) {
  const requestSession = accessToken;
  const headers = { Accept: "application/json", ...(options.headers || {}) };
  if (accessToken) headers.Authorization = "Bearer " + accessToken;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch(API + path, { cache: "no-store", ...options, headers });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Не удалось связаться с сервером. Проверь подключение и повтори запрос.");
  }
  let payload = {};
  try { payload = await response.json(); } catch {
    if (response.ok) throw new ApiError(0, "INVALID_RESPONSE", "Ответ не получен полностью. Повтори запрос.");
  }
  if (requestSession !== accessToken) throw new ApiError(401, "OLD_SESSION", "Сессия изменена.");
  if (!response.ok) {
    const error = payload.error || {};
    const code = error.code || "REQUEST_ERROR";
    const message = error.message || payload.detail || "Запрос отклонён сервером.";
    if (response.status === 401 && accessToken) {
      clearSession();
      showAuth("Сессия завершилась. Войди снова.");
    }
    throw new ApiError(response.status, code, typeof message === "string" ? message : "Проверь введённые данные.");
  }
  return payload;
}

function moneyString(value) {
  const number = Number(value);
  if (!Number.isFinite(number) || number < 0) throw new Error("Укажи корректную сумму.");
  return number.toFixed(2);
}
function makeKey(prefix) {
  const id = (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function")
    ? globalThis.crypto.randomUUID()
    : Date.now().toString(36) + "-" + Math.random().toString(36).slice(2);
  return prefix + "-" + id;
}
function showMessage(id, message, kind = "") {
  const target = byId(id);
  target.textContent = message || "";
  target.className = "form-message" + (kind ? " " + kind : "");
}
function errorText(error) {
  if (error.code === "OLD_SESSION") return "";
  if (error.code === "AUTH_NOT_CONFIGURED") {
    return "Авторизация отключена на сервере. Настрой AUTH_JWT_SECRET (не менее 32 символов) в .env и перезапусти приложение.";
  }
  if (error.code === "INSUFFICIENT_FUNDS") return "Недостаточно средств. Сначала пополни виртуальный кошелёк.";
  if (error.code === "OVERDUE_ACTIVE") return "Сначала погаси просроченный платёж. До этого новая покупка недоступна.";
  if (error.code === "PROFILE_REQUIRED") return "Для расчёта нужен синтетический профиль.";
  if (error.status === 422) return error.message || "Проверь формат и значения полей.";
  if (error.status === 403) return "Недостаточно прав для этого действия.";
  if (error.status === 404) return "Запись не найдена или больше недоступна.";
  if (error.status === 409) return error.message || "Операция конфликтует с текущим состоянием. Обнови данные и попробуй снова.";
  return error.message || "Что-то пошло не так. Попробуй ещё раз.";
}

function setAuthMode(mode) {
  const login = mode === "login";
  byId("login-form").hidden = !login;
  byId("register-form").hidden = login;
  byId("show-login").classList.toggle("active", login);
  byId("show-register").classList.toggle("active", !login);
  byId("show-login").setAttribute("aria-selected", String(login));
  byId("show-register").setAttribute("aria-selected", String(!login));
  byId("show-login").tabIndex = login ? 0 : -1;
  byId("show-register").tabIndex = login ? -1 : 0;
  byId("auth-title").textContent = login ? "Вход в SplitLab" : "Регистрация в SplitLab";
  byId("auth-intro").textContent = login
    ? "Уже пользовался SplitLab? Войди в тот же аккаунт, чтобы увидеть баланс и покупки. Вход сохраняется в этой вкладке до выхода или закрытия."
    : "Создай учебный аккаунт с вымышленным именем и отдельным паролем. Вход сохраняется в этой вкладке до выхода или закрытия.";
  showMessage("auth-message", "");
}
function showAuth(message = "") {
  document.body.classList.remove("signed-in");
  setAuthMode("login");
  byId("auth-section").hidden = false;
  byId("workspace").hidden = true;
  document.querySelectorAll(".auth-only").forEach((el) => { el.hidden = true; });
  showMessage("auth-message", message);
}
function showWorkspace() {
  document.body.classList.add("signed-in");
  byId("auth-section").hidden = true;
  byId("workspace").hidden = false;
  document.querySelectorAll(".auth-only").forEach((el) => { el.hidden = false; });
  byId("user-name").textContent = currentUser.display_name || currentUser.username;
}
function clearSession() {
  clockSessionGeneration++;
  clockState = null;
  clockBusy = false;
  renderClock();
  showMessage("clock-message", "");
  const dueDateInput = document.querySelector('input[name="first_due_date"]');
  if (dueDateInput) delete dueDateInput.dataset.clockDefault;
  if (byId("application-date-hint")) byId("application-date-hint").textContent = "Дата заявки будет рассчитана по учебному календарю после входа.";
  showMessage("tg-message", "");
  telegramUnavailable = false;
  byId("tg-settings").hidden = byId("tg-unpair").hidden = byId("tg-retry").hidden = true;
  discardLaunch();
  launchTarget = null;
  showMessage("catalog-message", "");
  rememberToken(null);
  currentUser = null;
  document.body.classList.remove("signed-in");
  resetProfile();
  paymentKeys.clear();
  applicationRetry = null;
  lists.clear();
  topupRetry = null;
  resetPaymentHelp();
  clearTimeout(resumeTimer);
  refreshSerial++;
  walletSerial++;
  linkSerial++;
  syncNotice("");
  byId("login-form").reset();
  byId("register-form").reset();
  byId("application-form").reset();
  byId("topup-form").reset();
  const customForm = byId("custom-product-form");
  if (customForm) customForm.reset();
  showMessage("custom-product-message", "");
  byId("products").replaceChildren(node("p", "empty-state", "Войди, чтобы загрузить каталог."));
  byId("orders-list").replaceChildren();
  byId("installments-list").replaceChildren();
  byId("transactions-list").replaceChildren();
  byId("reminders-list").replaceChildren();
  byId("payment-summary").replaceChildren();
  resetPilot();
  byId("wallet-balance").textContent = "—";
  byId("user-name").textContent = "";
  for (const id of ["wallet-message", "application-message"]) showMessage(id, "");
  delete byId("decision-card").dataset.applicationId;
  byId("decision-card").replaceChildren(node("p", "empty-state", "Войди, чтобы продолжить."));
  byId("selected-product-id").value = "";
  delete byId("selected-product-id").dataset.price;
  delete byId("selected-product-id").dataset.custom;
  byId("selected-product").textContent = "Сначала выбери товар в каталоге выше.";
  catalog = [];
  customCatalog = [];
}
function setButtonBusy(button, busy, text) {
  if (busy) {
    button.dataset.originalText = button.textContent;
    button.disabled = true;
    button.textContent = text;
  } else {
    button.disabled = false;
    if (button.dataset.originalText) button.textContent = button.dataset.originalText;
  }
}
function emptyState(container, message) {
  container.replaceChildren(node("p", "empty-state", message));
}
function statusLabel(status) {
  const labels = {
    pending: "Ожидает оплаты",
    paid: "Оплачен",
    overdue: "Просрочен",
    paid_late: "Оплачен с задержкой",
    active: "Активен",
    completed: "Завершён",
    sent: "Отправлено",
    failed: "Ошибка",
    cancelled: "Отменено",
    approved: "Одобрено",
    rejected: "Отклонено"
  };
  return labels[status] || status;
}
function reminderStatusLabel(status) {
  const labels = {
    pending: "Требует внимания",
    sent: "Отправлено",
    failed: "Не отправлено",
    cancelled: "Отменено"
  };
  return labels[status] || status;
}
function renderProducts() {
  const container = byId("products");
  container.replaceChildren();
  const items = catalog.concat(customCatalog);
  if (!items.length) {
    emptyState(container, "В каталоге пока нет доступных товаров.");
    return;
  }
  const artwork = new Set(["headphones", "keyboard", "monitor", "books", "backpack"]);
  items.forEach((product) => {
    const card = node("article", "product-card");
    const id = product.product_id;
    card.dataset.productId = id;
    const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    icon.setAttribute("class", "product-icon");
    icon.setAttribute("aria-hidden", "true");
    const use = document.createElementNS(icon.namespaceURI, "use");
    use.setAttribute("href", "#art-" + (artwork.has(id) ? id : "box"));
    icon.append(use);
    card.append(icon);
    const category = product.is_active === false ? product.category + " · мой товар" : product.category;
    card.append(node("div", "product-category", category));
    card.append(node("h3", "product-name", product.name));
    card.append(node("p", "product-description", product.description || "Учебный товар из синтетического каталога."));
    const bottom = node("div", "product-bottom");
    bottom.append(node("strong", "product-price", rubles(product.price)));
    const choose = node("button", "pick-button", "Выбрать");
    choose.type = "button";
    choose.addEventListener("click", () => selectProduct(product));
    bottom.append(choose);
    card.append(bottom);
    container.append(card);
  });
}
// A Telegram link is a navigation hint only. The API supplies the product and price.
function readLaunchTarget() {
  const params = new URLSearchParams(location.search);
  if (params.get("source") !== "telegram") return null;
  const product = params.get("product");
  const payments = params.get("section") === "payments";
  if (!product && !payments) return null;
  params.delete("product");
  params.delete("section");
  history.replaceState(null, "", location.pathname + "?" + params + location.hash);
  return payments ? {payments: true} : {product};
}
let launchTarget = readLaunchTarget();

async function followLaunchTarget(token) {
  const target = launchTarget;
  if (!target || token !== accessToken) return;
  if (target.payments) {
    launchTarget = null;
    goToSection("payments");
    return;
  }
  try {
    if (!/^[^/\\?#]{1,64}$/u.test(target.product) || [".", ".."].includes(target.product)) {
      throw new ApiError(404, "NOT_FOUND");
    }
    const product = await request("/products/" + encodeURIComponent(target.product));
    if (target !== launchTarget || token !== accessToken) return;
    if (product.product_id !== target.product || product.is_active !== true) {
      throw new ApiError(404, "NOT_FOUND");
    }
    selectProduct(product);
    showMessage("application-message", "Товар из Telegram. Проверь текущую цену и данные перед отправкой заявки.");
  } catch (error) {
    if (target !== launchTarget || token !== accessToken) return;
    launchTarget = null;
    goToSection("catalog");
    showMessage("catalog-message", error.status === 404
      ? "Этот товар больше недоступен. Выбери другой в каталоге."
      : "Не удалось открыть товар из Telegram. Выбери товар из каталога или снова открой его из чата.", "error");
  }
}

function selectProduct(product) {
  launchTarget = null;
  showMessage("catalog-message", "");
  byId("selected-product-id").value = product.product_id;
  byId("selected-product-id").dataset.price = product.price;
  byId("selected-product-id").dataset.custom = product.is_active === false ? "1" : "0";
  byId("selected-product").textContent = product.name + " · " + rubles(product.price);
  byId("application").scrollIntoView({ block: "start" });
  showMessage("application-message", "Товар выбран. Заполни профиль и отправь заявку.");
}
const profileNames = ["income", "monthly_expenses", "existing_obligations"];
function formField(form, name) {
  return form.elements.namedItem(name) || form.querySelector('[data-profile-field="' + name + '"]');
}
let profileVersion = null;
let profileRequest = 0;
let profileLocked = false;
let profileConflict = false;
let savedAlias = "";
let profileReadFailed = false;

function profileEdited() {
  return byId("profile-alias").value !== savedAlias || byId("profile-consent").checked ||
    profileNames.some(name => {
      const field = formField(profileForm, name);
      return field.validity.badInput || field.value !== (field.dataset.saved || "");
    });
}

function flagProfileConflict() {
  profileConflict = true;
  byId("profile-state").textContent = "Есть новая версия · черновик сохранён в форме";
  showMessage("profile-message", "Профиль изменён в другом окне. Твои правки остались в форме. «Загрузить заново» заменит их версией с сервера.", "error");
}
const profileForm = byId("profile-form");

function resetProfile() {
  profileRequest++;
  profileVersion = null;
  profileConflict = false;
  savedAlias = "";
  profileReadFailed = false;
  profileForm.reset();
  for (const name of profileNames) delete formField(profileForm, name).dataset.saved;
  byId("profile-panel").open = false;
  byId("profile-state").textContent = "Загрузка…";
  byId("profile-save").textContent = "Сохранить псевдоним";
  byId("profile-delete").hidden = true;
  showMessage("profile-message", "");
  toggleProfile(false);
}

function toggleProfile(busy) {
  profileLocked = busy;
  for (const control of profileForm.elements) {
    control.disabled = busy || (profileConflict && ["profile-save", "profile-delete"].includes(control.id)) || (profileVersion === null && control.id !== "profile-reload");
  }
}

function readAmounts(form) {
  const values = {};
  for (const name of profileNames) {
    const field = formField(form, name);
    if (!field.value || !field.checkValidity()) {
      field.focus();
      throw new Error("Заполни все три суммы вымышленными значениями от нуля.");
    }
    values[name] = moneyString(field.value);
  }
  return values;
}

async function loadProfile(background = false) {
  if (profileLocked) return;
  const edited = background && profileEdited();
  const id = ++profileRequest;
  if (!background || profileVersion === null) toggleProfile(true);
  try {
    const result = await request("/users/me/profile");
    if (id !== profileRequest) return;
    if (profileReadFailed && !profileConflict) showMessage("profile-message", "");
    profileReadFailed = false;
    if (background && profileVersion !== null) {
      if (result.version <= profileVersion) return;
      if (edited || profileEdited()) {
        flagProfileConflict();
        return;
      }
    }
    profileConflict = false;
    profileVersion = result.version;
    savedAlias = result.display_name || "";
    byId("profile-alias").value = result.display_name || "";
    byId("user-name").textContent = result.display_name || currentUser.username;
    for (const name of profileNames) {
      const field = formField(profileForm, name);
      field.value = field.dataset.saved = result.profile?.[name] ?? "";
    }
    byId("profile-consent").checked = false;
    byId("profile-save").textContent = "Сохранить псевдоним";
    byId("profile-delete").hidden = !result.profile_storage_consent;
    byId("profile-state").textContent = result.profile ? "Анкета сохранена" : "Анкета не сохранена";
    showMessage("profile-message", "");
  } catch (error) {
    if (id !== profileRequest) return;
    if (profileVersion === null) byId("profile-state").textContent = "Повтори загрузку";
    profileReadFailed = true;
    if (!profileConflict) showMessage("profile-message", errorText(error), "error");
    if (background) throw error;
  } finally {
    if (id === profileRequest) toggleProfile(false);
  }
}

async function updateProfile(remove) {
  if (profileVersion === null || profileLocked || profileConflict) return;
  const id = ++profileRequest;
  const body = { version: profileVersion };
  try {
    if (remove) {
      body.profile_storage_consent = false;
    } else {
      body.display_name = byId("profile-alias").value.trim() || null;
      if (byId("profile-consent").checked) {
        body.profile = readAmounts(profileForm);
        body.profile_storage_consent = true;
      } else if (profileNames.some(name => formField(profileForm, name).value !==
          (formField(profileForm, name).dataset.saved || ""))) {
        throw new Error("Для сохранения изменённых сумм отметь согласие или загрузи прежнюю анкету.");
      }
    }
    toggleProfile(true);
    const user = await request("/users/me", { method:"PATCH", body:JSON.stringify(body) });
    if (id !== profileRequest) return;
    currentUser = user;
    profileReadFailed = false;
    profileVersion = user.version;
    savedAlias = user.display_name || "";
    byId("user-name").textContent = user.display_name || user.username;
    byId("profile-alias").value = user.display_name || "";
    if (remove || body.profile) {
      for (const name of profileNames) {
        const field = formField(profileForm, name);
        field.value = field.dataset.saved = body.profile?.[name] ?? "";
        if (remove) formField(byId("application-form"), name).value = "";
      }
      byId("profile-delete").hidden = remove;
      byId("profile-state").textContent = remove ? "Анкета не сохранена" : "Анкета сохранена";
    }
    byId("profile-consent").checked = false;
    byId("profile-save").textContent = "Сохранить псевдоним";
    showMessage("profile-message", remove ? "Согласие отозвано. Анкета удалена." : "Изменения сохранены.", "success");
  } catch (error) {
    if (id !== profileRequest) return;
    if (error.status === 409) flagProfileConflict();
    else showMessage("profile-message", errorText(error), "error");
  } finally {
    if (id === profileRequest) toggleProfile(false);
  }
}

profileForm.addEventListener("submit", event => {
  event.preventDefault();
  updateProfile(false);
});
byId("profile-reload").addEventListener("click", () => {
  if (profileEdited() && !window.confirm("Заменить несохранённые правки профилем с сервера?")) return;
  void loadProfile();
});
byId("profile-consent").addEventListener("change", event => {
  byId("profile-save").textContent = event.target.checked ? "Сохранить профиль" : "Сохранить псевдоним";
});
byId("profile-delete").addEventListener("click", () => {
  if (window.confirm("Удалить сохранённую анкету и очистить суммы в заявке?")) updateProfile(true);
});
byId("profile-use").addEventListener("click", () => {
  try {
    const amounts = readAmounts(profileForm);
    for (const name of profileNames) formField(byId("application-form"), name).value = amounts[name];
    byId("decision-card").replaceChildren();
    byId("limit-button").focus();
    showMessage("application-message", "Суммы перенесены. Можно рассчитать лимит без покупки.", "success");
  } catch (error) {
    showMessage("profile-message", errorText(error), "error");
  }
});

function offerAlternatives(card, limit, excludedId) {
  const button = node("button", "button button-light", "Показать товары в пределах лимита");
  button.type = "button";
  const list = node("div", "profile-actions");
  list.setAttribute("aria-live", "polite");
  button.addEventListener("click", async () => {
    const session = accessToken;
    setButtonBusy(button, true, "Ищем товары…");
    list.replaceChildren();
    try {
      const params = new URLSearchParams({price_max: limit, page_size: "4"});
      const result = await request("/products?" + params);
      if (session !== accessToken || !button.isConnected) return;
      const options = result.items.filter(p => p.is_active && p.product_id !== excludedId &&
        Number(p.price) >= 0.04 && Number(p.price) <= Number(limit)).slice(0, 3);
      if (!options.length) {
        list.append(node("p", "small-muted", "Сейчас подходящих товаров нет."));
        return;
      }
      list.append(node("p", "small-muted", "Цены укладываются в расчётный лимит. Каждая заявка проверяется отдельно."));
      for (const product of options) {
        const pick = node("button", "pick-button", product.name + " · " + rubles(product.price));
        pick.type = "button";
        pick.addEventListener("click", () => {
          selectProduct(product);
          card.replaceChildren(node("p", "small-muted", "Проверь данные и отправь новую заявку."));
        });
        list.append(pick);
      }
      button.hidden = true;
    } catch (error) {
      if (session === accessToken && button.isConnected) {
        list.append(node("p", "form-message error", "Не удалось загрузить варианты. Попробуй ещё раз."));
      }
    } finally { setButtonBusy(button, false); }
  });
  card.append(button, list);
}

// Explain the server verdict even when the optional model is unavailable.
function decisionReason(decision, price) {
  if (decision.status === "rejected") {
    if (decision.reason_code === "OVERDUE_ACTIVE") {
      return "Есть просроченный взнос. Погаси просрочку, чтобы снять блокировку покупок. После задержки лимит может снизиться.";
    }
    if (decision.reason_code === "limit_below_minimum") {
      return "Расчётный лимит ниже минимального для покупки частями.";
    }
  }
  const amount = kopecks(price);
  const limit = kopecks(decision.limit);
  if (amount === null || limit === null) return "";
  if (decision.status === "rejected" && decision.reason_code === "requested_amount_exceeds_limit" && amount > limit) {
    return "Цена выше лимита на " + rubles((amount - limit) / 100) + ".";
  }
  if (decision.status === "approved" && amount <= limit) {
    return amount === limit ? "Цена равна лимиту." : "Цена ниже лимита на " + rubles((limit - amount) / 100) + ".";
  }
  return "";
}

function renderDecision(data) {
  const card = byId("decision-card");
  card.replaceChildren();
  card.dataset.applicationId = data.application?.application_id || "";
  const decision = data.decision || {};
  const approved = decision.status === "approved";
  card.append(node("span", "status-pill " + (approved ? "" : "declined"), approved ? "Заявка одобрена" : "Заявка отклонена"));
  const limit = node("div", "limit-number", rubles(decision.limit || "0.00"));
  card.append(limit);
  card.append(node("div", "result-meta", "Учебный лимит"));
  const productId = data.application?.product_id || byId("selected-product-id").value;
  const productName = (data.product && data.product.name) ||
    data.order?.product?.name ||
    catalog.concat(customCatalog).find(p => p.product_id === productId)?.name ||
    productId || "—";
  const reason = decisionReason(decision, data.application?.price);
  if (reason) card.append(node("p", "decision-reason", reason));
  const facts = [
    ["Товар", productName],
    ["Сумма заявки", rubles((data.application && data.application.price) || "0.00")],
    ["Расчёт", "Правила SplitLab"],
    ["Пояснение", (data.explanation_source || decision.explanation_source) === "llm"
      ? "GigaChat" : "Шаблон SplitLab"]
  ];
  facts.forEach(([label, value]) => {
    const row = node("div", "metric-row");
    row.append(node("span", "", label));
    row.append(node("b", "", value));
    card.append(row);
  });
  const explanation = data.explanation || decision.explanation;
  if (explanation) card.append(node("p", "explanation", explanation));
  if (decision.status === "rejected" && decision.reason_code === "requested_amount_exceeds_limit") {
    offerAlternatives(card, decision.limit, productId);
  }
  if (data.order && data.order.payment_plan) {
    const planTitle = node("h3", "plan-title", "График из четырёх платежей");
    planTitle.dataset.version = String(data.order.payment_plan.version || 1);
    card.append(planTitle);
    data.order.payment_plan.installments.forEach((item) => {
      const row = node("div", "metric-row plan-row");
      row.append(node("span", "", "Платёж " + item.sequence_no + " · " + formatDateRu(item.due_date)));
      row.append(node("b", "", rubles(item.amount)));
      card.append(row);
    });
    card.append(node("p", "small-muted", "Заказ и график сохранены в учебной базе. Пополнение кошелька и погашение выполняются отдельно."));
  }
  if (data.application && data.application.application_id) {
    const deleteButton = node("button", "small-action danger-action", "Удалить заявку");
    deleteButton.type = "button";
    deleteButton.addEventListener("click", () => {
      void deleteApplication(data.application, deleteButton);
    });
    card.append(deleteButton);
  }
}
let summaryRequest = 0;
async function loadSummary() {
  const id = ++summaryRequest;
  byId("pilot-panel").hidden = currentUser?.role !== "admin";
  const panel = byId("payment-summary");
  const stats = await request("/users/me/summary");
  if (id !== summaryRequest) return;
  panel.replaceChildren();
  if (!stats.total) return;
  const items = [
    ["Внесено", rubles(stats.paid_amount)],
    ["Вовремя из оплаченных", stats.paid
      ? stats.paid_on_time + " из " + stats.paid + " · " + stats.on_time_percent + "%"
      : "Пока нет оплат"],
    ["Осталось внести", rubles(stats.outstanding)],
    [stats.overdue ? "Старейший долг" : "Ближайшая дата",
      stats.next_due ? formatDateRu(stats.next_due) + " · " + rubles(stats.next_total) : "Всё оплачено"],
    ["С просрочкой сейчас", stats.overdue],
    ["Оплачено с задержкой", stats.paid_late]
  ];
  const progress = node("div", "summary-cell payment-progress");
  const bar = node("progress");
  bar.setAttribute("aria-label", "Количество оплаченных взносов");
  bar.max = stats.total;
  bar.value = stats.paid;
  progress.append(node("strong", "", "Оплачено " + stats.paid + " из " + stats.total + " взносов"), bar);
  panel.append(progress);
  for (const [label, value] of items) {
    const row = node("div", "summary-cell");
    row.append(node("span", "data-subtitle", label), node("strong", "", String(value)));
    panel.append(row);
  }
}

let walletSerial = 0;
async function loadWallet() {
  const serial = ++walletSerial;
  const wallet = await request("/wallets/me");
  if (serial !== walletSerial) return;
  byId("wallet-balance").textContent = rubles(wallet.balance);
  byId("wallet-notice").textContent = wallet.notice || "Виртуальные средства · не реальные деньги";
}
// Keep the last successful page visible while a request is pending or fails.
function pagedList(id, label, endpoint, size, render) {
  return async function load(page = lists.get(id)?.page || 1, focus = false) {
    const state = {page: lists.get(id)?.page || 1};
    lists.set(id, state);
    const separator = endpoint.includes("?") ? "&" : "?";
    let result;
    try {
      result = await request(endpoint + separator + "page=" + page + "&page_size=" + size);
    } catch (error) {
      if (lists.get(id) !== state) return;
      throw error;
    }
    if (lists.get(id) !== state) return;
    const pages = Math.ceil(result.total / (result.page_size || size));
    if (page > 1 && !result.items.length) return load(1, focus);
    state.page = result.page || page;
    const container = byId(id);
    render(result);
    if (pages > 1) {
      const nav = node("nav", "data-row");
      nav.setAttribute("aria-label", label);
      const note = node("span", "form-message error");
      note.setAttribute("role", "alert");
      const go = (text, target) => {
        const button = node("button", "small-action", text);
        button.type = "button";
        button.disabled = target < 1 || target > pages;
        button.addEventListener("click", async () => {
          note.textContent = "";
          try {
            await load(target, true);
          } catch (error) {
            note.textContent = errorText(error);
          }
        });
        return button;
      };
      nav.append(go("Назад", state.page - 1), node("span", "", state.page + " / " + pages),
        go("Далее", state.page + 1));
      container.append(nav, note);
    }
    if (focus) {
      container.tabIndex = -1;
      container.focus();
    }
  };
}

const loadProducts = pagedList("products", "Каталог", "/products", 100, (result) => {
  catalog = result.items || [];
  const selected = byId("selected-product-id");
  const available = catalog.concat(customCatalog);
  const current = available.find(product => product.product_id === selected.value);
  const complete = result.total <= catalog.length;
  if (selected.value && selected.dataset.custom !== "1" &&
      ((current && (current.is_active === false || current.price !== selected.dataset.price))
      || (!current && complete))) {
    selected.value = "";
    delete selected.dataset.price;
    delete selected.dataset.custom;
    byId("selected-product").textContent = "Выбери товар заново";
    showMessage("application-message", "Цена или доступность товара изменилась. Сверь каталог.", "error");
  }
  renderProducts();
});
let customRead = 0;
async function loadCustomProducts() {
  const serial = ++customRead;
  const session = accessToken;
  if (!accessToken) return;
  const result = await request("/products/custom");
  if (session !== accessToken || serial !== customRead) return;
  customCatalog = Array.isArray(result.items) ? result.items : [];
  renderProducts();
}
const customProductForm = byId("custom-product-form");
customProductForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button[type="submit"]');
  const name = form.elements.namedItem("name").value.trim();
  let price;
  try {
    price = moneyString(form.elements.namedItem("price").value);
  } catch {
    showMessage("custom-product-message", "Укажи корректную цену.", "error");
    return;
  }
  if (!name) {
    showMessage("custom-product-message", "Укажи название товара.", "error");
    return;
  }
  if (Number(price) < 0.04 || Number(price) > 999999999.99) {
    showMessage("custom-product-message", "Цена должна быть от 0.04 до 999999999.99 ₽.", "error");
    return;
  }
  const session = accessToken;
  setButtonBusy(button, true, "Добавляем…");
  try {
    const product = await request("/products/custom", {
      method: "POST",
      body: JSON.stringify({ name, price })
    });
    if (session !== accessToken) return;
    customRead++;
    customCatalog = [product, ...customCatalog.filter(item => item.product_id !== product.product_id)];
    form.reset();
    renderProducts();
    selectProduct(product);
    showMessage("custom-product-message", "Свой товар добавлен и уже выбран для заявки.", "success");
  } catch (error) {
    if (session !== accessToken) return;
    showMessage("custom-product-message", errorText(error), "error");
  } finally {
    setButtonBusy(button, false);
  }
});
async function changePlanInterval(order, plan, form) {
  const input = form.elements.namedItem("interval_days");
  const button = form.querySelector('button[type="submit"]');
  const interval = Number(input.value);
  if (!Number.isInteger(interval) || interval < 1 || interval > 365) {
    showMessage("payment-message", "Интервал должен быть целым числом от 1 до 365 дней.", "error");
    return;
  }
  setButtonBusy(button, true, "Сохраняем…");
  try {
    await request(`/payment-plans/${encodeURIComponent(plan.plan_id)}/interval`, {
      method: "PATCH",
      body: JSON.stringify({ interval_days: interval, version: plan.version })
    });
    input.defaultValue = String(interval);
    const card = byId("decision-card");
    if (card.dataset.applicationId === order.application_id) {
      card.replaceChildren(node("p", "empty-state", "Новый график доступен в разделе «Платежи»."));
    }
    const refreshed = await refreshClockViews();
    showMessage("payment-message", refreshed
      ? "Интервал между платежами обновлён."
      : "Интервал обновлён, но не все списки обновились. Нажми «Обновить».",
      refreshed ? "success" : "error");
  } catch (error) {
    showMessage("payment-message", errorText(error), "error");
  } finally {
    setButtonBusy(button, false);
  }
}
async function deleteApplication(order, button) {
  if (!window.confirm("Удалить заявку и её учебный заказ? Действие необратимо.")) return;
  setButtonBusy(button, true, "Удаляем…");
  try {
    await request(`/underwriting/applications/${encodeURIComponent(order.application_id)}`, {
      method: "DELETE"
    });
    if (byId("decision-card").dataset.applicationId === order.application_id) {
      byId("decision-card").replaceChildren(node("p", "empty-state", "Заявка удалена. Выбери товар и отправь новую."));
    }
    const refreshed = await refreshClockViews();
    showMessage("payment-message", refreshed
      ? "Заявка удалена."
      : "Заявка удалена, но не все списки обновились. Нажми «Обновить».",
      refreshed ? "success" : "error");
  } catch (error) {
    showMessage("payment-message", errorText(error), "error");
  } finally {
    setButtonBusy(button, false);
  }
}
const loadOrders = pagedList("orders-list", "Покупки", "/orders", 100, (result) => {
  const container = byId("orders-list");
  const card = byId("decision-card");
  const title = card.querySelector(".plan-title");
  const current = result.items?.find(row => row.application_id === card.dataset.applicationId);
  if (title && current?.payment_plan) {
    const plan = current.payment_plan;
    const remove = card.querySelector(".danger-action");
    if (remove && plan.installments.some(x => ["paid", "paid_late"].includes(x.status))) {
      remove.disabled = true;
      remove.textContent = "Удалить нельзя: есть оплаты";
    }
    if (String(plan.version) !== title.dataset.version) {
      title.textContent = "Актуальный график доступен в разделе «Платежи»";
      for (const row of card.querySelectorAll(".plan-row")) row.remove();
    }
  } else if (title && !current && result.total === result.items?.length) {
    card.replaceChildren(node("p", "empty-state", "Заказ больше не доступен. Обнови данные перед новой заявкой."));
  }
  const edits = new Map();
  for (const editor of container.querySelectorAll(".inline-editor")) {
    const input = editor.querySelector("input");
    if (editor.open || input.value !== input.defaultValue) {
      edits.set(editor.dataset.plan, {value: input.value, initial: input.defaultValue, open: editor.open});
    }
  }
  container.replaceChildren();
  if (!result.items || !result.items.length) {
    emptyState(container, "Покупок пока нет. Одобренная заявка создаст заказ и график.");
    return;
  }
  result.items.forEach((item) => {
    const row = node("article", "data-row order-row");
    const detail = node("div", "data-row-main");
    const productName = item.product && item.product.name ? item.product.name : "Учебная покупка";
    detail.append(node("strong", "", productName));
    const plan = item.payment_plan;
    const paidCount = plan && Array.isArray(plan.installments)
      ? plan.installments.filter(x => x.status === "paid" || x.status === "paid_late").length
      : 0;
    const planInfo = plan
      ? plan.payments_count + " платежа · интервал " + plan.interval_days + " дн. · " + statusLabel(plan.status)
      : statusLabel(item.status);
    detail.append(node("span", "data-subtitle", planInfo + " · " + formatDateRu(item.created_at)));
    row.append(detail);
    row.append(node("strong", "data-amount", rubles(item.total)));
    const controls = node("div", "order-controls");
    if (plan && plan.status === "active") {
      const editor = node("details", "inline-editor");
      editor.append(node("summary", "small-action", "Изменить интервал"));
      const form = node("form", "inline-form");
      const input = document.createElement("input");
      input.type = "number";
      input.name = "interval_days";
      input.min = "1";
      input.max = "365";
      input.step = "1";
      input.required = true;
      editor.dataset.plan = plan.plan_id;
      input.defaultValue = String(plan.interval_days);
      const edit = edits.get(plan.plan_id);
      if (edit) {
        editor.open = edit.open;
        if (edit.value !== edit.initial) {
          input.value = edit.value;
          if (edit.initial !== input.defaultValue && edit.value !== input.defaultValue) {
            editor.append(node("p", "small-muted", "График изменён в другом окне. Проверь новый интервал перед сохранением."));
          }
        }
      }
      input.setAttribute("aria-label", "Интервал между платежами в днях");
      const save = node("button", "small-action", "Сохранить");
      save.type = "submit";
      form.append(node("span", "inline-label", "Интервал, дн."), input, save);
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        void changePlanInterval(item, plan, form);
      });
      editor.append(form);
      controls.append(editor);
    }
    const deleteButton = node(
      "button", "small-action danger-action",
      paidCount > 0 ? "Удалить нельзя: есть оплаты" : "Удалить заявку"
    );
    deleteButton.type = "button";
    deleteButton.disabled = paidCount > 0;
    if (paidCount === 0) {
      deleteButton.addEventListener("click", () => { void deleteApplication(item, deleteButton); });
    }
    controls.append(deleteButton);
    row.append(controls);
    container.append(row);
  });
});
const loadInstallments = pagedList("installments-list", "Платежи", "/installments", 100, (result) => {
  const container = byId("installments-list");
  const archiveOpen = !!container.querySelector(".installment-archive[open]");
  container.replaceChildren();
  if (!result.items || !result.items.length) {
    emptyState(container, "Платежей пока нет. Сначала оформи одобренную учебную покупку.");
    return;
  }
  const renderRow = (item) => {
    const row = node("article", "data-row");
    const detail = node("div", "data-row-main");
    detail.append(node("strong", "", "Платёж " + item.sequence_no));
    detail.append(node("span", "data-subtitle", formatDateRu(item.due_date) + " · " + statusLabel(item.status)));
    row.append(detail);
    const amount = node("strong", "data-amount", rubles(item.amount));
    row.append(amount);
    if (item.status === "pending" || item.status === "overdue") {
      const pay = node("button", "small-action", "Оплатить");
      pay.type = "button";
      pay.addEventListener("click", () => payInstallment(item, pay));
      row.append(pay);
    } else {
      row.append(node("span", "status-text", statusLabel(item.status)));
    }
    return row;
  };
  const archived = result.items.filter(item => item.status === "paid" || item.status === "paid_late");
  const active = result.items.filter(item => item.status !== "paid" && item.status !== "paid_late");
  active.forEach(item => container.append(renderRow(item)));
  if (!active.length) {
    container.append(node("p", "empty-state", "Активных платежей нет. Оплаченные взносы — в архиве ниже."));
  }
  if (archived.length) {
    const archive = node("details", "installment-archive");
    archive.open = archiveOpen;
    archive.append(node("summary", "", "Архив оплаченных · " + archived.length));
    const list = node("div", "archive-list");
    archived.forEach(item => list.append(renderRow(item)));
    archive.append(list);
    container.append(archive);
  }
});
const loadTransactions = pagedList("transactions-list", "Операции", "/wallets/me/transactions", 20, (result) => {
  const container = byId("transactions-list");
  container.replaceChildren();
  if (!result.items || !result.items.length) {
    emptyState(container, "Операций пока нет. Пополни виртуальный кошелёк или погаси платёж.");
    return;
  }
  const labels = { seed_grant: "Стартовое начисление", topup: "Пополнение", payment: "Погашение", late_fee: "Пеня", refund: "Возврат" };
  result.items.forEach((item) => {
    const row = node("article", "data-row");
    const detail = node("div", "data-row-main");
    detail.append(node("strong", "", labels[item.kind] || item.kind));
    detail.append(node("span", "data-subtitle", formatDateTimeRu(item.created_at)));
    row.append(detail);
    row.append(node("strong", "data-amount " + (String(item.amount).startsWith("-") ? "negative" : "positive"), rubles(item.amount)));
    container.append(row);
  });
});
const loadReminders = pagedList("reminders-list", "Напоминания", "/reminders?channel=inapp&status=pending", 100, (result) => {
  const container = byId("reminders-list");
  container.replaceChildren();
  if (!result.items || !result.items.length) {
    emptyState(container, "Нет просроченных платежей и взносов со сроком в ближайшие два дня.");
    return;
  }
  result.items.forEach((item) => {
    const row = node("article", "data-row reminder-row");
    const detail = node("div", "data-row-main");
    detail.append(node("strong", "", item.kind === "upcoming" ? "Предстоящий платёж" : "Просроченный платёж"));
    detail.append(node("span", "data-subtitle", "Канал: " + channelLabel(item.channel) + " · " + formatDateTimeRu(item.scheduled_for)));
    row.append(detail);
    row.append(node("span", "status-text", reminderStatusLabel(item.status)));
    if (item.message_text) row.append(node("p", "reminder-message", item.message_text));
    container.append(row);
  });
});
let refreshSerial = 0;
let offline = navigator.onLine === false;
let clockReadSerial = 0;
let resumeTimer;

function validClockState(payload) {
  const today = payload?.today;
  const version = payload?.version;
  if (typeof today !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(today) ||
      !Number.isInteger(version) || version < 1) {
    throw new ApiError(0, "INVALID_CLOCK_RESPONSE", "Сервер вернул некорректную учебную дату.");
  }
  const parsed = new Date(today + "T00:00:00Z");
  if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== today) {
    throw new ApiError(0, "INVALID_CLOCK_RESPONSE", "Сервер вернул некорректную учебную дату.");
  }
  return { today, version };
}

function renderClock() {
  const date = byId("clock-date");
  if (!date) return;
  date.textContent = clockState ? formatDateRu(clockState.today) : "—";
  byId("clock-advance-day").disabled = clockBusy || !clockState;
  byId("clock-advance-week").disabled = clockBusy || !clockState;
  byId("clock-reset").disabled = clockBusy || !clockState;
  byId("clock-panel").setAttribute("aria-busy", String(clockBusy));
}

function syncClockApplicationDate(previousToday = null) {
  const hint = byId("application-date-hint");
  const input = document.querySelector('input[name="first_due_date"]');
  if (!clockState) return;
  if (input) {
    const previousDefault = previousToday
      ? addCalendarDays(previousToday, 7)
      : input.dataset.clockDefault || "";
    if (!input.value || (previousDefault && input.value === previousDefault)) {
      input.value = defaultDueDate();
      input.dataset.clockDefault = input.value;
    }
  }
  if (hint) {
    hint.textContent = "Учебная дата: " + formatDateRu(clockState.today) +
      ". По умолчанию первый платёж предлагается через 7 дней; дату можно изменить.";
  }
}

async function readClock(session, generation, read = ++clockReadSerial) {
  const result = await request("/clock/me");
  if (read !== clockReadSerial) return false;
  if (session !== accessToken || generation !== clockSessionGeneration) return false;
  const previousToday = clockState?.today || null;
  const next = validClockState(result);
  if (clockState && next.version < clockState.version) return false;
  clockState = next;
  renderClock();
  syncClockApplicationDate(previousToday);
  return true;
}

async function loadClock() {
  if (!accessToken || clockBusy) return;
  const session = accessToken;
  const generation = clockSessionGeneration;
  const read = ++clockReadSerial;
  showMessage("clock-message", "Загружаем учебную дату…");
  try {
    if (await readClock(session, generation, read)) {
      showMessage("clock-message", "Учебная дата загружена.", "success");
    }
  } catch (error) {
    if (session !== accessToken || generation !== clockSessionGeneration) return;
    if (read !== clockReadSerial) return;
    if (!clockState) byId("application-date-hint").textContent = "Учебная дата недоступна. Дата первого платежа не подставлена автоматически.";
    showMessage("clock-message", errorText(error), "error");
    throw error;
  }
}

async function refreshClockViews() {
  const results = await Promise.allSettled([
    loadOrders(1), loadInstallments(1), loadReminders(1), loadSummary()
  ]);
  return results.every(result => result.status === "fulfilled");
}

async function recoverClockAfterFailure(error, session, generation) {
  try {
    const loaded = await readClock(session, generation);
    if (!loaded) return;
    const refreshed = await refreshClockViews();
    if (session !== accessToken || generation !== clockSessionGeneration) return;
    const message = error.status === 409
      ? "Учебная дата изменилась в другой сессии. Текущее значение перечитано с сервера."
      : "Ответ на изменение даты не получен. Текущая дата перечитана с сервера; действие автоматически не повторялось.";
    showMessage("clock-message", refreshed
      ? message
      : message + " Некоторые списки не обновились — нажми «Обновить».", refreshed ? "success" : "error");
  } catch (readError) {
    if (session !== accessToken || generation !== clockSessionGeneration) return;
    clockState = null;
    renderClock();
    byId("application-date-hint").textContent = "Не удалось подтвердить учебную дату. Повтори загрузку даты перед новой операцией.";
    showMessage("clock-message",
      "Не удалось подтвердить результат изменения даты и перечитать дату: " + errorText(readError),
      "error");
  }
}

async function advanceClock(days) {
  if (!accessToken || !clockState || clockBusy || ![1, 7].includes(days)) return;
  const session = accessToken;
  const generation = clockSessionGeneration;
  const version = clockState.version;
  clockReadSerial++;
  clockBusy = true;
  renderClock();
  showMessage("clock-message", "Переводим учебную дату…");
  try {
    const result = await request("/clock/me/advance", {
      method: "POST",
      body: JSON.stringify({ days, version })
    });
    if (session !== accessToken || generation !== clockSessionGeneration) return;
    const previousToday = clockState.today;
    clockState = validClockState(result);
    renderClock();
    syncClockApplicationDate(previousToday);
    const refreshed = await refreshClockViews();
    if (session !== accessToken || generation !== clockSessionGeneration) return;
    showMessage("clock-message", refreshed
      ? "Учебная дата изменена. График и напоминания обновлены."
      : "Дата изменена, но не все списки обновились. Нажми «Обновить»; перевод даты повторять не нужно.",
    refreshed ? "success" : "error");
  } catch (error) {
    if (session !== accessToken || generation !== clockSessionGeneration) return;
    if (error.status === 409 || error.status === 0 || error.status >= 500 ||
        error.code === "NETWORK_ERROR" || error.code === "INVALID_RESPONSE" ||
        error.code === "INVALID_CLOCK_RESPONSE") {
      await recoverClockAfterFailure(error, session, generation);
    } else {
      showMessage("clock-message", errorText(error), "error");
    }
  } finally {
    if (session === accessToken && generation === clockSessionGeneration) {
      clockBusy = false;
      renderClock();
    }
  }
}

async function resetClock() {
  if (!accessToken || !clockState || clockBusy) return;
  const session = accessToken;
  const generation = clockSessionGeneration;
  const version = clockState.version;
  clockReadSerial++;
  clockBusy = true;
  renderClock();
  showMessage("clock-message", "Сбрасываем учебную дату…");
  try {
    const result = await request("/clock/me/reset", {
      method: "POST",
      body: JSON.stringify({ version })
    });
    if (session !== accessToken || generation !== clockSessionGeneration) return;
    const previousToday = clockState.today;
    clockState = validClockState(result);
    renderClock();
    syncClockApplicationDate(previousToday);
    const refreshed = await refreshClockViews();
    if (session !== accessToken || generation !== clockSessionGeneration) return;
    showMessage("clock-message", refreshed
      ? "Учебная дата сброшена к текущей дате UTC. График и напоминания обновлены."
      : "Дата сброшена, но не все списки обновились. Нажми «Обновить»; сброс повторять не нужно.",
    refreshed ? "success" : "error");
  } catch (error) {
    if (session !== accessToken || generation !== clockSessionGeneration) return;
    if (error.status === 409 || error.status === 0 || error.status >= 500 ||
        error.code === "NETWORK_ERROR" || error.code === "INVALID_RESPONSE" ||
        error.code === "INVALID_CLOCK_RESPONSE") {
      await recoverClockAfterFailure(error, session, generation);
    } else {
      showMessage("clock-message", errorText(error), "error");
    }
  } finally {
    if (session === accessToken && generation === clockSessionGeneration) {
      clockBusy = false;
      renderClock();
    }
  }
}


function syncNotice(text) {
  const status = byId("sync-status");
  status.textContent = text;
  status.hidden = !text;
}

function scheduleResume() {
  clearTimeout(resumeTimer);
  if (!accessToken || document.hidden) return;
  resumeTimer = setTimeout(() => {
    if (!accessToken || document.hidden) return;
    void refreshWorkspace(true);
  }, 250);
}
window.addEventListener("online", () => {
  offline = false;
  scheduleResume();
});
window.addEventListener("pageshow", event => { if (event.persisted) scheduleResume(); });
document.addEventListener("visibilitychange", scheduleResume);
window.addEventListener("offline", () => {
  offline = true;
  refreshSerial++;
  clearTimeout(resumeTimer);
  if (accessToken) syncNotice("Нет сети. Показаны последние данные. После подключения обновим их.");
});

async function refreshWorkspace(silent = false) {
  if (!accessToken) return;
  if (offline) {
    syncNotice("Нет сети. После подключения обновим данные.");
    return;
  }
  const serial = ++refreshSerial;
  const reads = [
    loadProfile(true),
    loadClock(), loadWallet(), loadProducts(), loadCustomProducts(), loadOrders(), loadInstallments(), loadTransactions(), loadReminders(), loadSummary()
  ];
  if (!telegramUnavailable && !byId("tg-pair").disabled && !byId("tg-unpair").disabled) {
    reads.push(loadTelegram(true));
  }
  const tasks = await Promise.allSettled(reads);
  if (serial !== refreshSerial || offline || !accessToken) return;
  const failed = tasks.filter((item) => item.status === "rejected");
  if (failed.length) {
    const first = failed[0].reason;
    if (first.status === 401) return;
    syncNotice("Часть данных могла устареть. Проверь соединение и нажми «Обновить».");
    if (!silent) showMessage("wallet-message", errorText(first), "error");
  } else {
    syncNotice("");
    if (!silent) showMessage("wallet-message", "Данные кабинета обновлены.", "success");
  }
}
async function refreshAfterSuccess(messageId, tasks) {
  const results = await Promise.allSettled(tasks);
  if (results.some((result) => result.status === "rejected") && accessToken) {
    showMessage(messageId, "Операция выполнена. Данные обновлены частично. Нажми «Обновить», повторять операцию не нужно.", "success");
  }
}
const fundPayment = byId("fund-payment");
const returnToPayments = byId("return-to-payments");
let fundingTarget = null;

function resetPaymentHelp() {
  fundingTarget = null;
  fundPayment.hidden = returnToPayments.hidden = true;
  showMessage("payment-message", "");
}

returnToPayments.addEventListener("click", () => {
  const title = byId("schedule-title");
  title.focus({preventScroll:true});
  title.scrollIntoView({block:"start"});
  returnToPayments.hidden = true;
});

function kopecks(value) {
  if (typeof value !== "string" || !/^\d+\.\d{2}$/.test(value)) return null;
  const amount = Number(value.replace(".", ""));
  return Number.isSafeInteger(amount) ? amount : null;
}

fundPayment.addEventListener("click", async () => {
  const target = fundingTarget;
  if (!target) return;
  setButtonBusy(fundPayment, true, "Проверяем баланс…");
  try {
    const serial = ++walletSerial;
    const wallet = await request("/wallets/me");
    if (target !== fundingTarget) return;
    if (serial !== walletSerial) throw new Error("Balance changed");
    const balance = kopecks(wallet.balance);
    const due = kopecks(target.amount);
    if (balance === null || due === null) throw new Error();
    const missing = due - balance;
    byId("wallet-balance").textContent = rubles(wallet.balance);
    resetPaymentHelp();
    if (missing <= 0) {
      showMessage("payment-message", "На этот взнос уже хватает средств. Проверь график перед оплатой.", "success");
      byId("schedule-title").focus();
      return;
    }
    const form = byId("topup-form");
    const input = form.elements.namedItem("amount");
    const amount = (missing / 100).toFixed(2);
    const fill = !input.value && !input.validity.badInput && missing <= Math.round(Number(input.max) * 100);
    if (fill) input.value = amount;
    showMessage("wallet-message", "На выбранный взнос не хватает " + rubles(amount) +
      (fill ? ". Проверь сумму и подтверди пополнение." : ". Проверь сумму пополнения в форме."));
    returnToPayments.hidden = false;
    input.focus({preventScroll:true});
    form.scrollIntoView({block:"center"});
  } catch {
    if (target === fundingTarget) showMessage("payment-message", "Не удалось проверить баланс. Попробуй ещё раз.", "error");
  } finally { setButtonBusy(fundPayment, false); }
});

async function payInstallment(item, button) {
  const installmentId = item.installment_id;
  const session = accessToken;
  resetPaymentHelp();
  setButtonBusy(button, true, "Обрабатываем…");
  const key = paymentKeys.get(installmentId) || makeKey("pay");
  paymentKeys.set(installmentId, key);
  try {
    const result = await request("/installments/" + encodeURIComponent(installmentId) + "/pay", {
      method: "POST",
      headers: { "Idempotency-Key": key }
    });
    paymentKeys.delete(installmentId);
    showMessage("payment-message", "Платёж обработан. Новый баланс: " + rubles(result.wallet_balance), "success");
    await refreshAfterSuccess("payment-message", [loadWallet(), loadOrders(), loadInstallments(), loadTransactions(1), loadReminders(1), loadSummary()]);
  } catch (error) {
    if (session !== accessToken) return;
    showMessage("payment-message", errorText(error), "error");
    if (error.code === "INSUFFICIENT_FUNDS") {
      fundingTarget = item;
      fundPayment.hidden = false;
    }
    setButtonBusy(button, false);
  }
  if (session === accessToken) byId("payment-message").scrollIntoView({block:"nearest"});
}
async function enterWorkspace(token, restoring = false, recoverOnFailure = false) {
  if (!restoring) rememberToken(null);
  // Validate before enabling background reads or replacing the current user.
  const auth = byId("auth-section");
  auth.inert = true;
  byId("session-recovery").hidden = true;
  showMessage("auth-message", "Проверяем вход…");
  try {
    currentUser = await request("/auth/me", {headers: {Authorization: "Bearer " + token}});
  } catch (error) {
    if (error.code === "OLD_SESSION") return;
    if (error.status === 401 || error.status === 403) {
      // A stale tab token must not consume a fresh Telegram launch.
      rememberToken(null);
      showAuth("Сессия завершилась. Войди снова.");
    } else {
      if (recoverOnFailure && !readStoredToken()) {
        rememberToken(token);
        accessToken = null;
      }
      showAuth("Не удалось проверить вход. Проверь соединение и повтори попытку.");
      byId("session-recovery").hidden = !readStoredToken();
    }
    return;
  } finally {
    auth.inert = false;
  }
  rememberToken(token);
  byId("login-form").reset();
  try {
    showWorkspace();
    updateShortcut();
    showMessage("auth-message", "");
    await refreshWorkspace();
    if (accessToken !== token) return;
    const dateInput = document.querySelector('input[name="first_due_date"]');
    if (!dateInput.value && clockState) dateInput.value = defaultDueDate();
    if (dateInput.value) dateInput.dataset.clockDefault = dateInput.value;
    await followLaunchTarget(token);
  } catch (error) {
    if (accessToken !== token) return;
    clearSession();
    showAuth(errorText(error));
  }
}

// The server verifies signed launch data. The URL flag only affects layout.
let launchData = new URLSearchParams(location.hash.slice(1)).get("tgWebAppData");
if (launchData) {
  history.replaceState(null, "", location.pathname + location.search);
  document.documentElement.classList.add("mini-app");
  byId("tg-login").hidden = byId("tg-login-hint").hidden = false;
}

const shortcuts = Array.from(byId("mini-nav").querySelectorAll("button"));
function updateShortcut() {
  if (!accessToken || !byId("mini-nav").offsetWidth) return;
  let active = shortcuts[0];
  for (const button of shortcuts) {
    const section = byId(button.dataset.section);
    if (section.getBoundingClientRect().top <= window.innerHeight * 0.4) active = button;
  }
  for (const button of shortcuts) {
    if (button === active) button.setAttribute("aria-current", "location");
    else button.removeAttribute("aria-current");
  }
}
function goToSection(id) {
  launchTarget = null;
  const section = byId(id);
  if (id === "profile-panel") section.open = true;
  const heading = section.querySelector("summary, h2");
  if (heading.tagName !== "SUMMARY") heading.tabIndex = -1;
  heading.focus({preventScroll: true});
  section.scrollIntoView({block: "start"});
  updateShortcut();
}
for (const button of shortcuts) {
  button.addEventListener("click", () => goToSection(button.dataset.section));
}
window.addEventListener("scroll", updateShortcut, {passive: true});
window.addEventListener("resize", updateShortcut);
if (document.documentElement.classList.contains("mini-app")) {
  byId("profile-panel").querySelector("summary").after(byId("tg-settings"));
  for (const brand of document.querySelectorAll("a.brand")) {
    brand.addEventListener("click", event => {
      event.preventDefault();
      window.scrollTo({top: 0});
    });
  }
}

function discardLaunch() {
  launchData = null;
  byId("tg-login").hidden = byId("tg-login-hint").hidden = byId("tg-pair").hidden = true;
}

function renderTelegram(linked) {
  byId("tg-settings").hidden = false;
  byId("tg-retry").hidden = true;
  byId("tg-unpair").hidden = !linked;
  byId("tg-pair").hidden = linked || !launchData;
  byId("tg-status").textContent = linked ? "Telegram привязан" : "Telegram не привязан";
  byId("tg-hint").textContent = linked
    ? "При следующем открытии вход через Telegram выполнится автоматически. Для напоминаний отправь боту /notify. Отключить их можно командой /stop."
    : launchData ? "Привяжи аккаунт, чтобы в следующий раз войти без пароля. Напоминания включаются отдельно."
    : "Для привязки открой приложение заново через /app в личном чате с ботом и войди с паролем.";
}
let linkSerial = 0;
function markTelegramUnavailable() {
  telegramUnavailable = true;
  discardLaunch();
  byId("tg-settings").hidden = true;
  byId("tg-unpair").hidden = byId("tg-retry").hidden = true;
}

async function loadTelegram(reportFailure = false) {
  if (telegramUnavailable) {
    byId("tg-settings").hidden = true;
    return;
  }
  const serial = ++linkSerial;
  const session = accessToken;
  byId("tg-retry").disabled = true;
  try {
    const result = await request("/users/me/telegram");
    if (serial !== linkSerial || session !== accessToken) return;
    if (typeof result.linked !== "boolean") throw new Error("Некорректный статус Telegram.");
    renderTelegram(result.linked);
  } catch (error) {
    if (serial !== linkSerial || session !== accessToken) return;
    if (error.status === 404 || error.code === "TELEGRAM_DISABLED") {
      markTelegramUnavailable();
      return;
    }
    byId("tg-settings").hidden = false;
    byId("tg-status").textContent = "Не удалось проверить привязку";
    byId("tg-hint").textContent = "Проверь соединение и повтори запрос.";
    byId("tg-retry").hidden = false;
    if (reportFailure === true) throw error;
  } finally { if (serial === linkSerial) byId("tg-retry").disabled = false; }
}
byId("tg-retry").addEventListener("click", loadTelegram);

async function telegramAction(action, auto = false) {
  const login = action === "login";
  const unlink = action === "unpair";
  const message = login ? "auth-message" : "tg-message";
  const button = byId("tg-" + action);
  const auth = byId("auth-section");
  const session = accessToken;
  if (button.disabled || button.hidden || (!unlink && !launchData)) return;
  if (!login && !window.confirm(unlink ? "Отвязать Telegram и остановить уведомления?" :
    "Разрешить вход в этот учебный аккаунт через текущий Telegram?")) return;
  linkSerial++;
  byId("tg-retry").disabled = false;
  if (login) auth.inert = true;
  if (auto) showMessage(message, "Проверяем вход через Telegram…");
  setButtonBusy(button, true, "Проверяем…");
  try {
    const result = await request(login ? "/auth/telegram" : "/users/me/telegram", {
      method: unlink ? "DELETE" : "POST",
      body: unlink ? undefined : JSON.stringify({ init_data: launchData })
    });
    if (accessToken !== session) return;
    discardLaunch();
    if (login) {
      auth.inert = false;
      await enterWorkspace(result.access_token, false, true);
    } else {
      renderTelegram(result.linked);
      showMessage(message, unlink ? "Привязка удалена." : "Готово. Теперь можно входить через Telegram.", "success");
    }
  } catch (error) {
    if (accessToken !== session) return;
    let kind = "error";
    let hint = "Не удалось связаться с Telegram. Попробуй ещё раз.";
    if (error.code === "TELEGRAM_NOT_LINKED") {
      setAuthMode("login");
      byId("tg-login").hidden = byId("tg-login-hint").hidden = true;
      if (auto) {
        kind = "";
        hint = "Telegram пока не привязан. Войди с паролем или зарегистрируйся, затем привяжи его в профиле.";
      } else {
        hint = "Telegram пока не привязан. Войди с паролем или зарегистрируйся, затем открой «Профиль».";
      }
    } else if (error.code === "TELEGRAM_INVALID" || error.code === "TELEGRAM_CONFLICT") {
      discardLaunch();
      if (!login) await loadTelegram();
      if (session !== accessToken) return;
      hint = error.code === "TELEGRAM_INVALID"
        ? "Не удалось подтвердить запуск. Закрой Mini App и снова открой /app в чате с ботом."
        : "Этот запуск уже использован или аккаунт связан с другим профилем. Снова открой /app и проверь привязку.";
    } else if (error.status === 404 || error.code === "TELEGRAM_DISABLED") {
      markTelegramUnavailable();
      if (auto) {
        hint = "";
        kind = "";
      } else {
        hint = "Вход через Telegram недоступен. Используй логин и пароль.";
      }
    } else if (error.status === 401 && login) {
      hint = "Связанный аккаунт недоступен. Войди с паролем или проверь статус учётной записи.";
    } else if (error.status === 403 || error.code === "AUTH_NOT_CONFIGURED" || error.code === "NETWORK_ERROR") {
      hint = errorText(error);
    }
    showMessage(message, hint, kind);
  } finally {
    if (login) auth.inert = false;
    setButtonBusy(button, false);
  }
}
for (const action of ["login", "pair", "unpair"]) {
  byId("tg-" + action).addEventListener("click", () => telegramAction(action));
}

byId("show-login").addEventListener("click", () => setAuthMode("login"));
byId("show-register").addEventListener("click", () => setAuthMode("register"));
for (const tabId of ["show-login", "show-register"]) {
  byId(tabId).addEventListener("keydown", (event) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const order = ["show-login", "show-register"];
    const index = order.indexOf(tabId);
    const target = event.key === "Home" ? order[0]
      : event.key === "End" ? order[order.length - 1]
      : event.key === "ArrowRight" ? order[(index + 1) % order.length]
      : order[(index + order.length - 1) % order.length];
    setAuthMode(target === "show-login" ? "login" : "register");
    byId(target).focus();
  });
}

byId("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  setButtonBusy(button, true, "Входим…");
  showMessage("auth-message", "");
  try {
    const values = new FormData(form);
    const result = await request("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username: values.get("username"), password: values.get("password") })
    });
    await enterWorkspace(result.access_token);
  } catch (error) {
    showMessage("auth-message", errorText(error), "error");
  } finally { setButtonBusy(button, false); }
});

byId("register-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  setButtonBusy(button, true, "Создаём аккаунт…");
  showMessage("auth-message", "");
  try {
    const values = new FormData(form);
    const username = String(values.get("username")).trim().toLowerCase();
    const password = String(values.get("password"));
    const displayName = String(values.get("display_name") || "").trim();
    await request("/auth/register", {
      method: "POST",
      body: JSON.stringify({ username, password, display_name: displayName || null })
    });
    const result = await request("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password })
    });
    form.reset();
    await enterWorkspace(result.access_token);
  } catch (error) {
    showMessage("auth-message", errorText(error), "error");
  } finally { setButtonBusy(button, false); }
});

byId("logout-button").addEventListener("click", () => {
  clearSession();
  setAuthMode("login");
  showAuth("Ты вышел из аккаунта.");
});
byId("refresh-button").addEventListener("click", () => refreshWorkspace());

byId("clock-advance-day").addEventListener("click", () => advanceClock(1));
byId("clock-advance-week").addEventListener("click", () => advanceClock(7));
byId("clock-reset").addEventListener("click", resetClock);

byId("topup-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  setButtonBusy(button, true, "Пополняем…");
  try {
    const amount = moneyString(new FormData(form).get("amount"));
    if (!topupRetry || topupRetry.amount !== amount) {
      topupRetry = { amount, key: makeKey("topup") };
    }
    const result = await request("/wallets/me/topup", {
      method: "POST",
      body: JSON.stringify({ amount, idempotency_key: topupRetry.key })
    });
    topupRetry = null;
    fundingTarget = null;
    fundPayment.hidden = true;
    if (!returnToPayments.hidden) showMessage("payment-message", "Баланс пополнен. Для оплаты выбери взнос.");
    form.reset();
    showMessage("wallet-message", "Виртуальный баланс пополнен на " + rubles(result.transaction.amount) + ".", "success");
    await refreshAfterSuccess("wallet-message", [loadWallet(), loadTransactions(1)]);
  } catch (error) {
    showMessage("wallet-message", errorText(error), "error");
  } finally { setButtonBusy(button, false); }
});

byId("limit-button").addEventListener("click", async () => {
  const applicationForm = byId("application-form");
  const profileFields = ["income", "monthly_expenses", "existing_obligations"];
  for (const name of profileFields) {
    const field = applicationForm.elements.namedItem(name);
    if (!field.value.trim() || !field.checkValidity()) {
      field.reportValidity();
      return;
    }
  }
  const button = byId("limit-button");
  setButtonBusy(button, true, "Рассчитываем…");
  try {
    const result = await request("/underwriting/me/limit", {
      method: "POST", body: JSON.stringify(readAmounts(applicationForm))
    });
    byId("decision-card").replaceChildren();
    byId("decision-card").append(node("span", "status-pill", "Предварительный расчёт"));
    byId("decision-card").append(node("div", "limit-number", rubles(result.available_limit)));
    byId("decision-card").append(node("div", "result-meta", result.blocked_by_overdue ? "Расчётный лимит · покупки заблокированы" : "Доступный учебный лимит"));
    [["Свободный доход", result.disposable_income], ["Базовый лимит", result.baseline_limit], ["История платежей", ({no_history:"Платежей ещё нет",on_time:"Без задержек",late:"Были задержки"})[result.history_status] || result.history_status], ["Множитель истории", formatMultiplier(result.history_multiplier)]].forEach(([label, value]) => {
      const row = node("div", "metric-row");
      row.append(node("span", "", label));
      row.append(node("b", "", ["Свободный доход", "Базовый лимит"].includes(label) ? rubles(value) : String(value)));
      byId("decision-card").append(row);
    });
    byId("decision-card").append(node("p", "small-muted", result.notice));
    showMessage("application-message", "Предварительный лимит рассчитан сервером.", "success");
  } catch (error) {
    showMessage("application-message", errorText(error), "error");
  } finally { setButtonBusy(button, false); }
});

byId("application-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = new FormData(form);
  const productId = String(values.get("product_id") || "");
  if (!productId) {
    showMessage("application-message", "Сначала выбери товар в каталоге.", "error");
    return;
  }
  const button = form.querySelector('button[type="submit"]');
  setButtonBusy(button, true, "Отправляем заявку…");
  try {
    const payload = {
      product_id: productId,
      profile: {
        income: moneyString(values.get("income")),
        monthly_expenses: moneyString(values.get("monthly_expenses")),
        existing_obligations: moneyString(values.get("existing_obligations"))
      },
      profile_storage_consent: false,
      first_due_date: values.get("first_due_date")
    };
    const body = JSON.stringify(payload);
    if (!applicationRetry || applicationRetry.body !== body) {
      applicationRetry = { body, key: makeKey("application") };
    }
    const result = await request("/underwriting/applications", {
      method: "POST",
      headers: { "Idempotency-Key": applicationRetry.key },
      body
    });
    applicationRetry = null;
    renderDecision(result);
    showMessage("application-message", result.order
      ? "Заявка одобрена: заказ и график сохранены."
      : "Решение сохранено. Новый заказ не создан.", result.order ? "success" : "error");
    await refreshAfterSuccess("application-message", [loadOrders(1), loadInstallments(1), loadTransactions(1), loadReminders(1), loadSummary()]);
  } catch (error) {
    showMessage("application-message", errorText(error), "error");
  } finally { setButtonBusy(button, false); }
});

const pilotColumns = [
  ["date", "Дата UTC"], ["registrations", "Регистрации"], ["applications", "Заявки"],
  ["approved", "Одобрено"], ["rejected", "Отказы"], ["orders", "Заказы"],
  ["completed_orders", "Из них закрыто"], ["payments", "Взносы"], ["paid_late", "С задержкой"]
];
function pilotCsv(report) {
  const values = report.days.map(day => pilotColumns.map(([key]) => day[key]));
  return [pilotColumns.map(([, title]) => title), ...values].map(line => line.join(";")).join("\r\n");
}
function renderPilot(report) {
  const output = byId("pilot-report");
  const totals = report.totals;
  const summary = node("div", "summary-grid");
  const rate = value => value == null ? "Нет данных" : value + "%";
  for (const [label, value, note] of [
    ["Одобрение заявок", report.approval_percent, totals.approved + " из " + totals.applications],
    ["Заказы закрыты", report.completion_percent, totals.completed_orders + " из " + totals.orders],
    ["Взносы вовремя", report.on_time_percent, (totals.payments - totals.paid_late) + " из " + totals.payments]
  ]) {
    const cell = node("div", "summary-cell");
    cell.append(node("span", "data-subtitle", label), node("strong", "", rate(value)), node("span", "small-muted", note));
    summary.append(cell);
  }
  const table = node("table", "pilot-table");
  table.append(node("caption", "", report.from + " — " + report.through + " · UTC"));
  const head = table.createTHead().insertRow();
  for (const [, title] of pilotColumns) {
    const th = node("th", "", title);
    th.scope = "col";
    head.append(th);
  }
  const body = table.createTBody();
  for (const day of [...report.days, {...totals, date:"Всего"}]) {
    const row = body.insertRow();
    const label = node("th", "", day.date);
    label.scope = "row";
    row.append(label);
    for (const [key] of pilotColumns.slice(1)) row.insertCell().textContent = day[key];
  }
  const scroll = node("div", "pilot-scroll");
  scroll.tabIndex = 0;
  scroll.setAttribute("role", "region");
  scroll.setAttribute("aria-label", "Показатели по дням, прокрутка по горизонтали");
  scroll.append(table);
  const download = node("button", "button button-light", "Скачать 7 дней в CSV");
  download.type = "button";
  download.addEventListener("click", () => {
    const url = URL.createObjectURL(new Blob(["\ufeff", pilotCsv(report)], {type:"text/csv;charset=utf-8"}));
    const link = node("a");
    link.href = url;
    link.download = "splitlab-" + report.through + ".csv";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  output.replaceChildren(summary, scroll, download);
}
let pilotRequest = 0;
function resetPilot() {
  pilotRequest++;
  byId("pilot-panel").hidden = true;
  byId("pilot-panel").open = false;
  byId("pilot-report").replaceChildren();
  byId("pilot-message").textContent = "";
  byId("pilot-refresh").disabled = false;
}
async function loadPilot() {
  if (currentUser?.role !== "admin" || !byId("pilot-panel").open) return;
  const id = ++pilotRequest;
  const button = byId("pilot-refresh");
  button.disabled = true;
  byId("pilot-message").textContent = "Собираем отчёт…";
  try {
    const report = await request("/admin/analytics");
    if (id !== pilotRequest) return;
    renderPilot(report);
    byId("pilot-message").textContent = "";
  } catch (error) {
    if (id !== pilotRequest) return;
    byId("pilot-report").replaceChildren();
    byId("pilot-message").textContent = "Отчёт недоступен. Повтори загрузку.";
  } finally {
    if (id === pilotRequest) button.disabled = false;
  }
}
byId("pilot-panel").addEventListener("toggle", loadPilot);
byId("pilot-refresh").addEventListener("click", loadPilot);

function addCalendarDays(value, days) {
  const date = new Date(value + "T00:00:00Z");
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}
function defaultDueDate() {
  return clockState ? addCalendarDays(clockState.today, 7) : "";
}
setAuthMode("login");
async function restoreSession() {
  const token = readStoredToken();
  if (token) {
    await enterWorkspace(token, true);
    if (accessToken || readStoredToken()) return;
  }
  if (launchData && !telegramUnavailable && !byId("tg-login").hidden) {
    await telegramAction("login", true);
    return;
  }
  byId("session-recovery").hidden = true;
  showAuth();
}
byId("session-retry").addEventListener("click", restoreSession);
byId("session-forget").addEventListener("click", () => {
  rememberToken(null);
  byId("session-recovery").hidden = true;
  showAuth();
});
void restoreSession();
