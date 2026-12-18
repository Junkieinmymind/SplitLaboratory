# SplitLab — текущее состояние проекта

> 19 декабря 2026 г. В #86 исправлены восстановление сеанса, чтение истории и отображение последнего интервала. [Проверки релиза](../QA_E2E_REPORT.md). В main вошли синхронизация профилей #78 и личные товары, изменение интервала, удаление заявок до оплаты и архив #81. Персональные часы интегрированы. Сеанс вкладки проверяется при перезагрузке. Статус production сверяйте по SHA Railway и отпечатку интерфейса.

> 18 декабря 2026 г. Ветка интеграции включает персональные часы #38–#40, окно напоминаний #4, тесты сохранности операций #2 и проверки #45, #47, #48, #50. Статус production подтверждается только SHA деплоя. Для старых баз см. [порядок перехода](../SQLITE_V1.md). Без ключа GigaChat доступны шаблоны.

> 16 декабря 2026 г. В main приняты #42 с #30, #35–#37, затем #19, #16 и #17. Актуальны [карта проекта](../PROJECT_BOARD.md), [план](../ROADMAP.md) и [инструкция запуска](../TELEGRAM.md). Ниже сохранена история предыдущих итераций.

## 1. Назначение продукта

SplitLab — учебный BNPL-прототип по кейсу «Купи сейчас — заплати потом». Это демонстрационная система, а не настоящий кредитор, платёжный сервис или кредитный скоринг.

Целевой пользовательский путь:

Маркетплейс вымышленных товаров → заявка → детерминированная оценка лимита → простое объяснение → учебная покупка → четыре недельных платежа → симуляция задержки → напоминание → история операций.

Используются только синтетические данные. Реальных списаний, банковских интеграций и реальных финансовых анкет нет.

## 2. Что реализовано в исходном прототипе

- FastAPI приложение и API:
  - `GET /api/health`
  - `GET /api/products`
  - `POST /api/assess`
  - `POST /api/simulate`
  - `GET /api/metrics`
- Каталог из пяти вымышленных товаров.
- Детерминированный риск-движок в `src/splitlab/risk.py`.
- Underwriter рассчитывает все числовые значения; Explainer формирует текстовое объяснение.
- Шаблонное объяснение работает без GigaChat credentials; GigaChat и LangGraph — optional.
- Симулятор делит покупку на четыре недельных платежа и показывает искусственные задержки.
- Дополнительный Telegram-бот на aiogram.
- Тесты, Ruff, GitHub Actions, Docker; независимый benchmark из 50 основных и 9 граничных сценариев, Docker healthcheck/smoke и Python 3.12 lock policy теперь находятся в `main`. Исправления PR #15/#18 были включены через цепочку PR #12 → #10 → #8 → #1.

## 3. Состояние хранения данных

В основной ветке используется SQLite + Tortoise ORM. Существующая таблица `demo_events` и агрегированные метрики сохранены.

**PR #21 объединён в main 12.12.2026** (squash commit `3629646ee244c6de5f13c34b6fbd687526b83369`). Он добавил доменные модели:
- `User`, `DemoProfile` (только для синтетического профиля с opt-in), `Product`;
- `UnderwritingApplication`, `UnderwritingDecision`;
- `Order`, `PaymentPlan`, `Installment`;
- `Wallet`, `WalletTransaction` (append-only ledger), `Payment`, `Reminder`, `AuditLog` (audit metadata для операторских действий).

В `src/splitlab/bnpl.py` добавлены доменные операции:
- создание виртуального кошелька;
- пополнение с конфигурируемым верхним пределом и idempotency key;
- создание заказа и ровно четырёх взносов с начальным интервалом семь дней только для approved application;
- погашение installment из виртуального баланса: сумма берётся из БД, ownership проверяется, Payment + ledger + balance + status обновляются в одной транзакции;
- повтор операции с тем же ключом не создаёт дубликат; недостаточный баланс не создаёт payment/ledger debit;
- после погашения всех четырёх частей заказ и план переходят в completed.

Денежные суммы новых доменных записей хранятся целыми копейками (minor units); SQLite настроен с WAL, foreign keys и busy timeout. Интеграционные тесты покрывают точное деление суммы, ledger reconciliation, idempotency, ownership, insufficient funds, rejected application и завершение плана. PR #23 добавил SQLite persistence reminders с уникальностью `(installment_id, kind, channel)` и повторной проверкой owner/status/amount/due_date. PR #25 добавил в main Auth C1: регистрацию/login, Argon2 hashes, JWT, DB-backed роли, optimistic version для profile/admin disable и audit_log.

**Границы текущей реализации:**
- PR #27 merged 13.12.2026: protected `/api/v1` routes for wallet/ledger/top-up, catalog, limit/applications, orders/plans/installments, payments and reminder reads are now in main.
- Auth C1 is implemented in main after PR #25: its routes provide DB-backed identity/roles. Domain routes must use this dependency rather than trusting client-supplied `user_id`.
- `/api/v1` uses integer kopecks and canonical money strings with two decimals; calculate_limit_minor implements the approved minor-unit formula. Legacy calculate_limit and `/api/assess` remain unchanged in whole RUB.
- C2 opt-in and C5 active-overdue gate are implemented in PR #27: no profile storage without consent; revocation deletes demo_profiles. C5 reads only trusted status overdue and never infers it from due_date. Personal clocks are implemented. Automatic debits and fees are not supported.
- Схема создаётся аддитивно через Tortoise `generate_schemas=True`; версионируемый migration workflow для последующих изменений ещё нужен.
- Реальные деньги, банковские и платёжные интеграции отсутствуют. Все balances/top-ups/payments — учебные виртуальные операции.

## 4. AI-агенты внутри продукта

В main есть Underwriter и Explainer, а Reminder Agent core и persistence добавлены PR #20/#23. PR #27 добавил owner-scoped GET /api/v1/reminders и GET /api/v1/reminders/{id}; PR #28 показывает сохранённые reminder drafts в UI. Сроки сверяет timeline.py. В совместном режиме бот доставляет уведомления по подписке /notify после привязки. После перезапуска подписку включают заново.

## 5. Стек и инструменты

| Область | Текущее состояние |
|---|---|
| Python | 3.12 |
| Зависимости | `uv 0.13.10`, `pyproject.toml`, `uv.lock` (Python 3.12 only); PR #25 adds PyJWT and pwdlib/Argon2 |
| Backend | FastAPI |
| Валидация | Pydantic |
| База | SQLite |
| ORM | Tortoise ORM 1.1.9 |
| AI | Optional GigaChat и LangGraph |
| Telegram | Optional aiogram |
| Frontend | Статические HTML/CSS/JS, сейчас раздаёт FastAPI |
| Vite + Nginx | Не внедрены; это отдельная будущая архитектурная задача |
| Auth | PR #25: PyJWT HS256, pwdlib/Argon2, DB-backed role/active checks, operator-only admin seed, audit log |
| ORM migrations | Отдельный версионируемый workflow для новых сущностей ещё не подготовлен |

## 6. Pull Requests и интеграционные ветки

Проверено 13.12.2026:

| PR | Ветка → база | Состояние | Содержание |
|---|---|---|---|
| [#1](https://github.com/Junkieinmymind/SplitLaboratory/pull/1) | `feat/splitlab-demo-platform` → `main` | **Merged 05.12.2026** (`311c5e1d2d77b10fb282435699675220f0e44fea`) | Исходный прототип и итоговая интеграция всей stacked-цепочки |
| [#8](https://github.com/Junkieinmymind/SplitLaboratory/pull/8) | `feature/uv-package-management` → `feat/splitlab-demo-platform` | **Merged 05.12.2026** (`e91e02284c5d1a0673ca7478f8b388227d63b9ab`) | Переход на uv, lock-файл, Docker и CI |
| [#10](https://github.com/Junkieinmymind/SplitLaboratory/pull/10) | `feature/tortoise-orm-foundation` → `feature/uv-package-management` | **Merged 05.12.2026** (`ea2328740a45b6cc52ec3fd76b3e8d607bc6bfe1`) | Tortoise ORM для `demo_events` |
| [#12](https://github.com/Junkieinmymind/SplitLaboratory/pull/12) | `feature/agent-shared-memory` → `feature/tortoise-orm-foundation` | **Merged 05.12.2026** (`306aa044f3c5d1cf53645343f03e3166b841b6a2`) | Общая файловая память и onboarding пяти AI-профилей |
| [#15](https://github.com/Junkieinmymind/SplitLaboratory/pull/15) | `fix/project-audit-hardening` → `feature/agent-shared-memory` | **Merged 05.12.2026** | Аудит и приоритетная консолидация, merge `3f7fbf7ceee301e7bba0dc4bf15f1e6dab84df76` |
| [#16](https://github.com/Junkieinmymind/SplitLaboratory/pull/16) | `feature/SL-e2e-qa-docker` → `feature/agent-shared-memory` | Open, исходная работа участника; совпадающие smoke/Docker изменения вошли через PR #15/#18 | QA smoke, Docker healthcheck, persistence |
| [#17](https://github.com/Junkieinmymind/SplitLaboratory/pull/17) | `feature/SL-risk-independent-benchmark` → `feature/agent-shared-memory` | Open, исходная работа участника; executable benchmark вошёл через PR #15/#18 | Benchmark methodology and 9 boundary cases |
| [#18](https://github.com/Junkieinmymind/SplitLaboratory/pull/18) | `fix/priority-three-hardening` → `fix/project-audit-hardening` | **Merged 05.12.2026 в PR #15** | QA smoke, independent benchmark и Python 3.12 lock; merge `6c4950e5bca750260224724053dabcbf9405ac16` |
| [#20](https://github.com/Junkieinmymind/SplitLaboratory/pull/20) | `feature/SL-reminder-agent` → `main` | **Merged 12.12.2026** (`4200b547f75f8fd1b318035f2caff6f4a2aa4073`) | Детерминированный Reminder Agent core, 29 unit-тестов |
| [#23](https://github.com/Junkieinmymind/SplitLaboratory/pull/23) | `feature/SL-04-reminder-persistence` → `main` | **Merged 12.12.2026** (`76a296b4341e488e675b24c073773730ea339a96`) | Модель `Reminder`, уникальный ключ, owner/facts revalidation и идемпотентное сохранение pending drafts; public routes не добавлены |
| [#21](https://github.com/Junkieinmymind/SplitLaboratory/pull/21) | `feature/SL-02-wallet-ledger-foundation` → `main` | **Merged 12.12.2026** (`3629646ee244c6de5f13c34b6fbd687526b83369`) | Доменные модели wallets/ledger/orders/plans/installments/payments и транзакционные сервисы |
| [#25](https://github.com/Junkieinmymind/SplitLaboratory/pull/25) | `feature/SL-auth-api` → `main` | **Merged 12.12.2026** (`1d0ddddab6c56c06601da811dd91e2effb6c3677`) | C1 Auth: Argon2, JWT, role checks, admin seed, audit log, registration/login/me/admin endpoints |
| [#27](https://github.com/Junkieinmymind/SplitLaboratory/pull/27) | `feature/SL-bnpl-api-v1` → `main` | **Merged 13.12.2026** (`51eb70d2d3d0826837a2465f74d3086ccda107fd`) | Authenticated BNPL API v1, C2 consent, C5 gate, minor-unit Risk Engine and read-only admin rules |
| [#28](https://github.com/Junkieinmymind/SplitLaboratory/pull/28) | `feature/SL-05-frontend-wallet-ui` → `main` | **Merged 13.12.2026** (`151b10e812d80f25a04f96f32724620a182f6e00`) | Authenticated static UI: auth, wallet, catalog, application, order history, installments, ledger and reminder reads |
| [#29](https://github.com/Junkieinmymind/SplitLaboratory/pull/29) | `feature/SL-06-full-bnpl-e2e` → `main` | **Merged 13.12.2026** (`e572a05950a7de352b71d8276d105b0cc714adbb`) | API E2E across app restart and authenticated Docker smoke with SQLite volume persistence |

Ветки в таблице выше относятся к истории PR. База новых изменений — main.

## 7. Issues и владельцы

Обновление от 15 декабря 2026 года. [Распределение задач и ревью](../TEAM_ROLES.md) охватывает #31–#34. Остаток по #2 и #4 ведёт @KotesNaiomnik, по #3 — @susejjj. #5 и #6 закрыты. Для проверки статуса см. [открытые задачи](https://github.com/Junkieinmymind/SplitLaboratory/issues).

## 8. Ролевые AI-профили

[Старт по Issue](KICKOFF.md) помогает выбрать один из шести профилей. Для веба и Telegram используются отдельные инструкции.

## 9. Известные ограничения и незакрытые пробелы

- Для сверки графика используется персональная учебная дата. Сброс к UTC не отменяет оплату и наступившую просрочку.
- Доменные таблицы/сервисы для virtual wallets, top-ups, orders, plans, installments, payments и ledger находятся в main после PR #21; C1 Auth — после PR #25; protected BNPL API v1 — после PR #27; authenticated UI — после PR #28. API E2E и Docker persistence checks интегрированы PR #29. В #42 добавлена проверка Chrome через WebDriver с настоящим API.
- В `main` 50 expected labels frozen, добавлены 9 boundary cases, evaluator сравнивает фактические ответы с эталоном; генератор больше не вызывает `calculate_limit`. CI подтвердил 59/59 rule-conformance.
- Формула лимита — учебная эвристика, не банковская политика.
- GigaChat и Telegram требуют credentials и не считаются live-проверенными только потому, что адаптеры присутствуют.
- В PR #18 `requires-python` ограничен `>=3.12,<3.13`, Ruff target установлен в `py312`, `uv.lock` перегенерирован pinned `uv 0.13.10` и теперь задаёт `==3.12.*`. В финальном CI `uv lock --check` успешно прошёл.
- Vite/Nginx и разбиение FastAPI на APIRouter не входят в текущий объём PR #8/#10/#12.


## 10. Целевая спецификация MVP (04.12.2026)

Создана и утверждена Product Owner целевая спецификация на основе комплекта участника: docs/mvp-spec/ (ARCHITECTURE, DATABASE, API, AI_CONTEXT, DECISIONS_PENDING). Это целевое состояние поверх текущего прототипа, а не утверждение о реализованном runtime-коде.

- Документационная ветка: `docs/mvp-spec-integration`; PR #14 был успешно смержен 04.12.2026 в `feature/agent-shared-memory` (merge commit `db88fc924fe42fe7fc191e6b6d55cb7fe15281e2`).
- Решения C1 (минимальная авторизация), C2 (opt-in для синтетического профиля), C5 (отдельный gate активной просрочки) и C7 (Python 3.12/runtime dependency policy) приняты как целевые.
- C6 runtime-редактирование риск-параметров администратором отклонено; admin имеет только read-only просмотр конфигурации.
- Отложены: пеня 10%, автосписание/виртуальное время, миграция на React/Vite и удаление legacy API.
- C1 Auth реализован в main через PR #25. PR #27 добавил C2 opt-in, C5 active-overdue gate и protected BNPL API v1; PR #28 объединил authenticated UI; PR #29 — API E2E и Docker persistence smoke. C6 риск-конфигурация остаётся read-only через GET /api/v1/admin/risk-rules. Пени, автосписание, виртуальное время и миграция на React/Vite отложены.
- Административный Issue #13 закрыт 04.12.2026; отдельные голосования не нужны. Технические задачи остаются в Issues #2–#6, а Issues #7/#9/#11 отслеживают изменения в открытых PR #8/#10/#12.

## 11. Аудит и исправления 03–05.12.2026

Ветка `fix/project-audit-hardening` была объединена в `feature/agent-shared-memory` через PR #15 05.12.2026 (merge `3f7fbf7ceee301e7bba0dc4bf15f1e6dab84df76`). В неё перед этим был объединён PR #18 (merge `6c4950e5bca750260224724053dabcbf9405ac16`). Эти исправления затем вошли в `main` через #12 → #10 → #8 → #1. В интеграционную ветку и далее в `main` вошли:

- Risk/AI workflow вынесен из event loop FastAPI; числовые поля и дни задержки валидируются строго, включая запрет JSON boolean.
- Остаток суммы четырёх частей относится к последнему платежу.
- Метрики считаются ORM COUNT-запросами, а не загрузкой всех событий в память.
- `/api/health` проверяет доступность БД и возвращает 503, если она недоступна.
- Каталог вынесен внутрь пакета Python; CI дополнительно собирает wheel и проверяет наличие JSON-каталога.
- Telegram /demo использует Risk Engine; 50 CSV-сценариев обозначены как самосогласованные регрессионные фикстуры, а не независимый benchmark.
- Обновлены устаревшие статусы PR/Issues и противоречивые формулировки в README и целевой спецификации.

PR #21 добавил доменные модели и сервисы для virtual wallet/ledger/order/payment plan/installments/payments; PR #20/#23 добавили Reminder Agent core и pending persistence; PR #25 добавил C1 Auth. PR #27 реализовал защищённые BNPL API v1, C2 opt-in, C5 gate, minor-unit Risk Engine и read-only admin risk rules. PR #28 переключил UI на v1; PR #29 добавил API E2E persistence и Docker restart smoke. Несоответствие Python runtime закрыто в PR #18; Auth dependencies включены в uv.lock через PR #25.

Основная ветка `main` больше не README-only: 05.12.2026 в неё интегрирована вся цепочка PR #12 → #10 → #8 → #1. Финальная сборка на merge-коммите `311c5e1d2d77b10fb282435699675220f0e44fea` прошла CI: [run #153](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/47494015046) — success.


## 12. Приоритетные исправления 05.12.2026

В PR #18 (`fix/priority-three-hardening`, был основан на PR #15) и последующем merge PR #15 объединены три ближайшие технические задачи:

- QA/audit: DB-aware /api/health (SELECT 1 и HTTP 503 database_unavailable) и Docker HEALTHCHECK сохранены. PR #29 добавил TestClient restart persistence test для user/wallet/order/installments/payment/ledger и расширил black-box Docker smoke: auth, wallet top-up, underwriting, order, four installments, repayment, payment/ledger/reminder reads. После остановки и повторного запуска контейнера с тем же volume данные и idempotency подтверждаются. Final PR CI #29: 81 pytest passed, Ruff, node syntax, wheel, Docker build/health/smoke passed. В #42 добавлены Chrome E2E и проверка уведомлений по подписке.
- Independent Risk benchmark: 50 frozen cases + 9 boundary cases, expected reason codes, генератор только входных данных, evaluator только сравнивает actual с frozen expected, AST guard запрещает circular generation. B05 исправлен: 10 050 ₽ при лимите 10 100 ₽ — approved. Финальный CI подтверждает 59/59 rule-conformance; это не predictive accuracy.
- Python 3.12: `requires-python = ">=3.12,<3.13"`, Ruff `py312`, uv.lock с `requires-python = "==3.12.*"`; CI использует pinned uv 0.13.10 и `uv lock --check`.

Финальный CI после объединения PR #18 в PR #15: [run #140](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/47493237565) — success: uv lock check, Ruff, 28 pytest passed (1 warning), wheel и Docker smoke. PR #18 и PR #15 объединены в `feature/agent-shared-memory`; PR #16/#17 оставлены открытыми как авторские ветки участников. Затем `feature/agent-shared-memory` вошла в `main` через PR #12 → #10 → #8 → #1; финальный CI на `main` — [run #153](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/47494015046), success. Issues #7, #9 и #11 закрыты как выполненные.
