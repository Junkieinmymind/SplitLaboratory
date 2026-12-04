# SplitLab — текущее состояние проекта

> Последняя проверка: 4 декабря 2026 года. Это снимок состояния веток и Pull Requests на указанную дату; перед началом новой задачи проверь GitHub ещё раз.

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
- Тесты, Ruff, GitHub Actions, Docker и синтетический CSV из 50 сценариев.

## 3. Состояние хранения данных

В исходном варианте SQLite использовался только для агрегированных событий `demo_events` (тип события, результат, дата). Сырые значения дохода, расходов и обязательств не сохраняются.

В ветке `feature/tortoise-orm-foundation` и зависящем от неё PR #10 текущий event storage переведён на Tortoise ORM:
- модель `DemoEvent` отображает существующую таблицу `demo_events`;
- Tortoise подключается через FastAPI lifespan;
- запись событий и подсчёт метрик выполняются асинхронно;
- тест проверяет, что старая таблица и накопленные события остаются читаемыми.

**Важно:** ORM-фундамент пока не слит в интеграционную ветку. Модели `DemoAccount`, `Purchase`, `Installment` и `LedgerEntry` ещё не реализованы. Их разработка относится к Issue #2. Не утверждай, что баланс и история платежей уже работают.

## 4. AI-агенты внутри продукта

Сейчас продуктовая цепочка содержит Underwriter и Explainer. Reminder Agent пока не реализован. Его задача — определять напоминания по фактическим срокам и статусам платежей, а не придумывать их через LLM.

## 5. Стек и инструменты

| Область | Текущее состояние |
|---|---|
| Python | 3.12 |
| Зависимости | `uv 0.13.10`, `pyproject.toml`, `uv.lock` в PR #8 |
| Backend | FastAPI |
| Валидация | Pydantic |
| База | SQLite |
| ORM | Tortoise ORM 1.1.9 в PR #10 |
| AI | Optional GigaChat и LangGraph |
| Telegram | Optional aiogram |
| Frontend | Статические HTML/CSS/JS, сейчас раздаёт FastAPI |
| Vite + Nginx | Не внедрены; это отдельная будущая архитектурная задача |
| ORM migrations | Отдельный версионируемый workflow для новых сущностей ещё не подготовлен |

## 6. Pull Requests и интеграционные ветки

Проверено 04.12.2026:

| PR | Ветка → база | Состояние | Содержание |
|---|---|---|---|
| [#1](https://github.com/Junkieinmymind/SplitLaboratory/pull/1) | `feat/splitlab-demo-platform` → `main` | Open, не merged | Исходный прототип и пять ролевых Copilot-профилей |
| [#8](https://github.com/Junkieinmymind/SplitLaboratory/pull/8) | `feature/uv-package-management` → `feat/splitlab-demo-platform` | Open, не merged | Переход на uv, lock-файл, Docker и CI |
| [#10](https://github.com/Junkieinmymind/SplitLaboratory/pull/10) | `feature/tortoise-orm-foundation` → `feature/uv-package-management` | Open, не merged | Tortoise ORM для `demo_events` |
| [#12](https://github.com/Junkieinmymind/SplitLaboratory/pull/12) | `feature/agent-shared-memory` → `feature/tortoise-orm-foundation` | Open, mergeable, не merged | Общая файловая память и onboarding пяти AI-профилей |

Текущая рабочая ветка этой документации — `feature/agent-shared-memory`; она основана на `feature/tortoise-orm-foundation`. PR с файловой памятью будет стековым поверх PR #10.

Рабочие ветки участников созданы 04.12.2026 от `feature/agent-shared-memory`; их PR должны быть направлены обратно в эту интеграционную ветку:

| Участник | Рабочая ветка | Issue |
|---|---|---|
| @Ksenia-chop | `feature/SL-backend-wallet-ledger` | #2 |
| @susejjj | `feature/SL-risk-independent-benchmark` | #3 |
| @KotesNaiomnik | `feature/SL-reminder-agent` | #4 |
| @LirikaLis | `feature/SL-frontend-wallet-reminders` | #5 |
| @kraxmal123097 | `feature/SL-e2e-qa-docker` | #6 |

Порядок интеграции веток: PR #8 → PR #10 → PR с файловой памятью. PR #1 остаётся отдельным открытым PR из исходной feature-ветки в main. Не вливай PR самостоятельно.

## 7. Issues и владельцы

| Issue | Направление | Человек-владелец | Состояние на дату проверки |
|---|---|---|---|
| [#2](https://github.com/Junkieinmymind/SplitLaboratory/issues/2) | Backend: счета, покупки, платежи, ledger | @Ksenia-chop | Open; ORM обязателен |
| [#3](https://github.com/Junkieinmymind/SplitLaboratory/issues/3) | Независимые 50 тест-кейсов и метрики | @susejjj | Documentation complete; implementation handed off to Backend. PR в `feature/SL-risk-independent-benchmark`. |
| [#4](https://github.com/Junkieinmymind/SplitLaboratory/issues/4) | Reminder Agent | @KotesNaiomnik | Open; зависит от контракта Backend |
| [#5](https://github.com/Junkieinmymind/SplitLaboratory/issues/5) | Frontend/Telegram: баланс, график, напоминания | @LirikaLis | Open |
| [#6](https://github.com/Junkieinmymind/SplitLaboratory/issues/6) | QA/DevOps: E2E и Docker smoke test | @kraxmal123097 | Open |
| [#11](https://github.com/Junkieinmymind/SplitLaboratory/issues/11) | Общая файловая память и onboarding AI | Product Owner | Open; реализация в PR #12 |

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
- Проблема circular validation в 50-case CSV выявлена и задокументирована в Issue #3; методика независимого benchmark готова, внедрение в код — задача Backend (Issue #2/#3).
- Формула лимита — учебная эвристика, не банковская политика.
- GigaChat и Telegram требуют credentials и не считаются live-проверенными только потому, что адаптеры присутствуют.
- Vite/Nginx и разбиение FastAPI на APIRouter не входят в текущий объём PR #8/#10/#11.


## 10. Целевая спецификация MVP (04.12.2026)

Создана и утверждена Product Owner целевая спецификация на основе комплекта участника: docs/mvp-spec/ (ARCHITECTURE, DATABASE, API, AI_CONTEXT, DECISIONS_PENDING). Это целевое состояние поверх текущего прототипа, а не утверждение о реализованном runtime-коде.

- Документационная ветка: docs/mvp-spec-integration; PR #14 направляется в feature/agent-shared-memory.
- Решения C1 (минимальная авторизация), C2 (opt-in для синтетического профиля), C5 (отдельный gate активной просрочки) и C7 (Python 3.12/runtime dependency policy) приняты как целевые.
- C6 runtime-редактирование риск-параметров администратором отклонено; admin имеет только read-only просмотр конфигурации.
- Отложены: пеня 10%, автосписание/виртуальное время, миграция на React/Vite и удаление legacy API.
- Код проекта и зависимости не менялись в рамках документационной спецификации; реализация C1/C2/C5 остаётся отдельной backend-работой.
- Административный Issue #13 больше не нужен и закрывается; технические задачи остаются в Issues #2–#6.


## 11. Issue #3: Independent Benchmark (Risk & Data Analyst)

**Владелец:** @susejjj (Risk & Data Analyst)  
**Ветка:** `feature/SL-risk-independent-benchmark` (от `feature/agent-shared-memory`)  
**Документ:** `docs/mvp-spec/RISK_INDEPENDENT_BENCHMARK.md`  
**Статус:** Документация и методика готовы; внедрение в код передано Backend.

### Суть проблемы

В исходном прототипе `generate_demo_data.py` формировал `expected_limit` и `expected_approved` через ту же функцию `calculate_limit`, которую затем проверял `evaluate_demo_data.py`. Это **circular validation**: общая ошибка формулы попадала и в эталон, и в проверяемое значение, и evaluator её не видел. Тест подтверждал самосогласованность, а не независимую точность.

### Что сделано

- Проблема circular validation выявлена и задокументирована.
- Подготовлена **независимая reference-процедура** (целочисленная арифметика по формуле из README, без импорта `splitlab.risk` и без вызова `calculate_limit`).
- Независимо пересчитаны **50 синтетических сценариев** из `data/demo_cases.csv`: **50/50 совпадений, 100% rule-conformance**.
- Добавлены **9 boundary-тестов**, закрывающих пробелы исходной выборки:
  - точный минимум L=1000 и запросы на ±1 от лимита;
  - переходы округления L=10000 ↔ L=10100 при k=0.75;
  - cap-граница B=30000 ↔ B=29999;
  - отрицательный disposable income (D=0);
  - L=900 < 1000 (отказ по минимуму).
- Confusion matrix по 50 сценариям: TN=33, FP=0, FN=0, TP=17, mismatches=0.
- **Итого: 59/59 (100.0%) rule-conformance.**

### Методология

Формула (независимый пересчёт, не `calculate_limit`):
1. `D = max(Income - Expenses - Obligations, 0)`
2. `B = min(floor(D * 30 / 100), 30000)`
3. `L* = floor(B * multiplier_percent / 10000) * 100` (multiplier: 100 / 75 / 40)
4. Решение: `L* < 1000` → reject `limit_below_minimum`; `Requested > L*` → reject `requested_amount_exceeds_limit`; иначе approve.

### Интерпретация результата

Это **rule-conformance accuracy** (соответствие утверждённой детерминированной формуле), а НЕ:
- predictive accuracy,
- оценка кредитного риска,
- доказательство fairness или отсутствия bias.

Формула, коэффициенты, пороги и округление Risk Engine **не изменялись**.

### Что передано Backend для внедрения

- `data/demo_cases.csv` — зафиксировать expected-колонки как immutable fixture.
- `scripts/generate_demo_data.py` — убрать импорт/вызов `calculate_limit`, генерировать только входы.
- `scripts/evaluate_demo_data.py` — вызывать `calculate_limit` только для actual, сравнивать с frozen expected.
- `tests/test_demo_data.py` — добавить анти-circular guard (FAIL, если генератор импортирует `calculate_limit`).
- `tests/test_risk.py` — добавить boundary-тесты B01–B09.
- Опционально: добавить константы `ENGINE_VERSION` и `RULESET_VERSION` в `src/splitlab/risk.py` отдельным PR.

### Артефакты в репозитории

- `docs/mvp-spec/RISK_INDEPENDENT_BENCHMARK.md` — полная методика, decision table (50 + 9), метрики.
- `data/demo_cases_boundary.csv` — 9 boundary-сценариев.
- Обновлён `docs/agent-context/CURRENT_STATE.md` (этот раздел).