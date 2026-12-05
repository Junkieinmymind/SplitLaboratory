# SplitLab — текущее состояние проекта

> Последняя проверка: 5 декабря 2026 года. Статусы PR и CI перепроверены через GitHub; перед началом следующей задачи обнови этот снимок.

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

В исходном варианте SQLite использовался только для агрегированных событий `demo_events` (тип события, результат, дата). Сырые значения дохода, расходов и обязательств не сохраняются.

В основной ветке `main` текущий event storage переведён на Tortoise ORM:
- модель `DemoEvent` отображает существующую таблицу `demo_events`;
- Tortoise подключается через FastAPI lifespan;
- запись событий и подсчёт метрик выполняются асинхронно;
- тест проверяет, что старая таблица и накопленные события остаются читаемыми.

**Важно:** Tortoise ORM и модель `DemoEvent` уже находятся в `main` после слияния PR #10. Целевые модели `wallets`, `wallet_transactions`, `orders`, `payment_plans`, `installments` и `payments` ещё не реализованы. Их разработка относится к Issue #2; использовать имена и поля из `docs/mvp-spec/DATABASE.md`, не вводить параллельные `DemoAccount`/`LedgerEntry`. Не утверждай, что баланс и история платежей уже работают.

## 4. AI-агенты внутри продукта

Сейчас продуктовая цепочка содержит Underwriter и Explainer. Reminder Agent пока не реализован. Его задача — определять напоминания по фактическим срокам и статусам платежей, а не придумывать их через LLM.

## 5. Стек и инструменты

| Область | Текущее состояние |
|---|---|
| Python | 3.12 |
| Зависимости | `uv 0.13.10`, `pyproject.toml`, `uv.lock` (Python 3.12 only), изменения #15/#18 включены в `main` |
| Backend | FastAPI |
| Валидация | Pydantic |
| База | SQLite |
| ORM | Tortoise ORM 1.1.9 |
| AI | Optional GigaChat и LangGraph |
| Telegram | Optional aiogram |
| Frontend | Статические HTML/CSS/JS, сейчас раздаёт FastAPI |
| Vite + Nginx | Не внедрены; это отдельная будущая архитектурная задача |
| ORM migrations | Отдельный версионируемый workflow для новых сущностей ещё не подготовлен |

## 6. Pull Requests и интеграционные ветки

Проверено 05.12.2026:

| PR | Ветка → база | Состояние | Содержание |
|---|---|---|---|
| [#1](https://github.com/Junkieinmymind/SplitLaboratory/pull/1) | `feat/splitlab-demo-platform` → `main` | **Merged 05.12.2026** (`311c5e1d2d77b10fb282435699675220f0e44fea`) | Исходный прототип и итоговая интеграция всей stacked-цепочки |
| [#8](https://github.com/Junkieinmymind/SplitLaboratory/pull/8) | `feature/uv-package-management` → `feat/splitlab-demo-platform` | **Merged 05.12.2026** (`e91e02284c5d1a0673ca7478f8b388227d63b9ab`) | Переход на uv, lock-файл, Docker и CI |
| [#10](https://github.com/Junkieinmymind/SplitLaboratory/pull/10) | `feature/tortoise-orm-foundation` → `feature/uv-package-management` | **Merged 05.12.2026** (`ea2328740a45b6cc52ec3fd76b3e8d607bc6bfe1`) | Tortoise ORM для `demo_events` |
| [#12](https://github.com/Junkieinmymind/SplitLaboratory/pull/12) | `feature/agent-shared-memory` → `feature/tortoise-orm-foundation` | **Merged 05.12.2026** (`306aa044f3c5d1cf53645343f03e3166b841b6a2`) | Общая файловая память и onboarding пяти AI-профилей |
| [#15](https://github.com/Junkieinmymind/SplitLaboratory/pull/15) | `fix/project-audit-hardening` → `feature/agent-shared-memory` | **Merged 05.12.2026** | Аудит и приоритетная консолидация, merge `3f7fbf7ceee301e7bba0dc4bf15f1e6dab84df76` |
| [#16](https://github.com/Junkieinmymind/SplitLaboratory/pull/16) | `feature/SL-e2e-qa-docker` → `feature/agent-shared-memory` | Open, исходная работа участника; совпадающие smoke/Docker изменения вошли через PR #15/#18 | QA smoke, Docker healthcheck, persistence |
| [#17](https://github.com/Junkieinmymind/SplitLaboratory/pull/17) | `feature/SL-risk-independent-benchmark` → `feature/agent-shared-memory` | Open, исходная работа участника; executable benchmark вошёл через PR #15/#18 | Benchmark methodology and 9 boundary cases |
| [#18](https://github.com/Junkieinmymind/SplitLaboratory/pull/18) | `fix/priority-three-hardening` → `fix/project-audit-hardening` | **Merged 05.12.2026 в PR #15** | QA smoke, independent benchmark и Python 3.12 lock; merge `6c4950e5bca750260224724053dabcbf9405ac16`

`feature/agent-shared-memory` остаётся общей интеграционной веткой команды. PR #18 был объединён в audit-ветку PR #15, PR #15 — в `feature/agent-shared-memory`, а затем сама интеграционная ветка вошла в `main` через PR #12 → #10 → #8 → #1 05.12.2026. Исходные PR участников #16/#17 оставлены открытыми, чтобы сохранить историю и авторство; их дублирующие QA/Risk-изменения уже покрыты консолидированным кодом в `main`.

Рабочие ветки участников созданы 04.12.2026 от `feature/agent-shared-memory`; их PR должны быть направлены обратно в эту интеграционную ветку:

| Участник | Рабочая ветка | Issue |
|---|---|---|
| @Ksenia-chop | `feature/SL-backend-wallet-ledger` | #2 |
| @susejjj | `feature/SL-risk-independent-benchmark` | #3 |
| @KotesNaiomnik | `feature/SL-reminder-agent` | #4 |
| @LirikaLis | `feature/SL-frontend-wallet-reminders` | #5 |
| @kraxmal123097 | `feature/SL-e2e-qa-docker` | #6 |

Цепочка интеграции завершена в обратном порядке зависимостей: PR #12 → PR #10 → PR #8 → PR #1. Все четыре PR закрыты как merged; `main` теперь содержит приложение, uv/uv.lock, Tortoise ORM, общую файловую память AI-агентов и аудиторские/QA-исправления PR #15/#18. Все пять веток участников продолжают базироваться на `feature/agent-shared-memory`; их будущие PR следует направлять в эту интеграционную ветку, а не создавать параллельные копии уже слитой цепочки.

## 7. Issues и владельцы

| Issue | Направление | Человек-владелец | Состояние на дату проверки |
|---|---|---|---|
| [#2](https://github.com/Junkieinmymind/SplitLaboratory/issues/2) | Backend: счета, покупки, платежи, ledger | @Ksenia-chop | Open; ORM обязателен |
| [#3](https://github.com/Junkieinmymind/SplitLaboratory/issues/3) | Независимые 50 тест-кейсов и метрики | @susejjj | Open; исполняемая реализация консолидирована в feature через PR #15/#18; авторский PR #17 открыт |
| [#4](https://github.com/Junkieinmymind/SplitLaboratory/issues/4) | Reminder Agent | @KotesNaiomnik | Open; зависит от контракта Backend |
| [#5](https://github.com/Junkieinmymind/SplitLaboratory/issues/5) | Frontend/Telegram: баланс, график, напоминания | @LirikaLis | Open |
| [#6](https://github.com/Junkieinmymind/SplitLaboratory/issues/6) | QA/DevOps: E2E и Docker smoke test | @kraxmal123097 | Open; smoke/Docker checks консолидированы в feature через PR #15/#18; авторский PR #16 открыт |
| [#11](https://github.com/Junkieinmymind/SplitLaboratory/issues/11) | Общая файловая память и onboarding AI | Product Owner | **Closed 05.12.2026**; PR #12 включён в `main` |

Текущая проверка разрешений:
- @susejjj — Write.
- @ksenia-chop — Write.
- @kraxmal123097 — Write.
- @LirikaLis — Write.
- @KotesNaiomnik — Write (проверено 04.12.2026).

Проверка 04.12.2026: все пять участников имеют Write-доступ. Issue #6 назначен @kraxmal123097.

## 8. Ролевые AI-профили

Пять профилей лежат в `.github/agents/`:
- `backend-engineer.agent.md`
- `risk-data-analyst.agent.md`
- `ai-integration-engineer.agent.md`
- `frontend-telegram-ux.agent.md`
- `qa-devops-engineer.agent.md`

Это профили поведения и области ответственности, а не автоматически запущенные процессы. Каждый участник должен открыть репозиторий в поддерживаемом IDE, выбрать профиль и передать ему свой Issue либо скопировать профиль в свой AI-инструмент. Координация происходит через GitHub Issues, ветки, PR и общую файловую память.

## 9. Известные ограничения и незакрытые пробелы

- Reminder Agent ещё не реализован.
- Балансы, покупки и отдельные платежи ещё не хранятся в БД.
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
- Код проекта и зависимости не менялись в рамках документационной спецификации; реализация C1/C2/C5 остаётся отдельной backend-работой.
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

Объединённые PR #15/#18 не добавляют auth, кошелёк/ledger, заказы, сохранённый график платежей или Reminder Agent: эти модули остаются незавершёнными задачами Issues #2–#6. Несоответствие Python runtime закрывается в PR #18: lock создан в CI через uv 0.13.10 и проверяется `uv lock --check`.

Основная ветка `main` больше не README-only: 05.12.2026 в неё интегрирована вся цепочка PR #12 → #10 → #8 → #1. Финальная сборка на merge-коммите `311c5e1d2d77b10fb282435699675220f0e44fea` прошла CI: [run #153](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/47494015046) — success.


## 12. Приоритетные исправления 05.12.2026

В PR #18 (`fix/priority-three-hardening`, был основан на PR #15) и последующем merge PR #15 объединены три ближайшие технические задачи:

- QA/audit consolidation: сохраняется DB-aware `/api/health` из PR #15 (SELECT 1 и HTTP 503 `database_unavailable`); добавлены Docker HEALTHCHECK, black-box smoke каталога/assessment/four-part simulation/metrics и проверка SQLite volume после перезапуска. Runtime v1 E2E для auth/wallet/order/installments/overdue/reminder остаётся заблокирован до появления соответствующего backend.
- Independent Risk benchmark: 50 frozen cases + 9 boundary cases, expected reason codes, генератор только входных данных, evaluator только сравнивает actual с frozen expected, AST guard запрещает circular generation. B05 исправлен: 10 050 ₽ при лимите 10 100 ₽ — approved. Финальный CI подтверждает 59/59 rule-conformance; это не predictive accuracy.
- Python 3.12: `requires-python = ">=3.12,<3.13"`, Ruff `py312`, uv.lock с `requires-python = "==3.12.*"`; CI использует pinned uv 0.13.10 и `uv lock --check`.

Финальный CI после объединения PR #18 в PR #15: [run #140](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/47493237565) — success: uv lock check, Ruff, 28 pytest passed (1 warning), wheel и Docker smoke. PR #18 и PR #15 объединены в `feature/agent-shared-memory`; PR #16/#17 оставлены открытыми как авторские ветки участников. Затем `feature/agent-shared-memory` вошла в `main` через PR #12 → #10 → #8 → #1; финальный CI на `main` — [run #153](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/47494015046), success. Issues #7, #9 и #11 закрыты как выполненные.
