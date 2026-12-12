# SplitLab — BNPL Learning Ecosystem

**SplitLab** — учебный BNPL-прототип: маркетплейс вымышленных товаров, прозрачный расчёт демонстрационного лимита, объяснение результата и симулятор четырёх недельных платежей.

> Только образовательный проект. Здесь нет реальных займов, кредитного скоринга, списаний или платёжных интеграций. Используйте исключительно синтетические данные.

## Что уже реализовано

- Веб-интерфейс: каталог, калькулятор лимита, симулятор платежей.
- Детерминированный underwriting на Python и отдельный explainability-слой.
- Опциональная интеграция GigaChat и оркестрация через LangGraph.
- Шаблонный fallback — приложение запускается даже без API-ключа.
- Симулятор распределяет сумму ровно на четыре платежа и показывает даты/задержки.
- FastAPI, SQLite и Tortoise ORM: помимо demo_events, в основной код добавлены доменные модели виртуального кошелька, ledger, заказов, графиков, installments, payments, reminders и audit log. src/splitlab/bnpl.py обслуживает доменные операции баланса/покупок/погашений; src/splitlab/reminders.py планирует и сохраняет напоминания. C1 Auth (Argon2/JWT, DB-backed роли и admin audit) интегрирован в main через PR #25; публичные BNPL API-маршруты и интеграция с интерфейсом остаются следующим этапом.
- Reminder Agent: детерминированное формирование предстоящих/просроченных напоминаний, безопасный шаблонный fallback, опциональное перефразирование GigaChat и идемпотентное хранение по платежу/типу/каналу. Автоматической доставки пока нет.
- Дополнительный Telegram-бот на aiogram.
- Docker, GitHub Actions, pytest и независимые синтетические benchmark fixtures.

## Управление Python-проектом

Для Python-зависимостей используется [uv](https://docs.astral.sh/uv/). Поддерживается только Python 3.12; точные версии зависимостей фиксируются в `uv.lock`. Для воспроизводимого окружения проекта используйте uv 0.13.10.

Установи uv по [официальной инструкции](https://docs.astral.sh/uv/getting-started/installation/). Затем из корня репозитория выполни:

```bash
uv python install 3.12
uv sync --locked --extra dev
```

Запуск приложения:

```bash
uv run --locked uvicorn splitlab.api:app --reload
```

Открой http://127.0.0.1:8000. Документация API: http://127.0.0.1:8000/docs.

Активация виртуального окружения вручную не требуется: `uv run` использует проектное окружение `.venv`.

## Полная установка дополнительных модулей

Чтобы установить инструменты разработки, GigaChat/LangGraph и Telegram-бота:

```bash
uv sync --locked --all-extras
cp .env.example .env
```

Укажи GIGACHAT_CREDENTIALS, если у команды есть разрешённый ключ API. Не добавляй ключ в Git. Без него Explainer автоматически использует шаблонное объяснение. Для Telegram задай TELEGRAM_BOT_TOKEN.

GigaChat SDK требует корректно настроенных сертификатов НУЦ Минцифры. Не отключай проверку TLS. Актуальные настройки подключения смотри в [официальной документации GigaChat](https://developers.sber.ru/docs/ru/gigachain/tools/python/gigachat).

## Демонстрационная формула лимита

Обозначения: I — доход в месяц, E — расходы, O — другие обязательства.

1. Свободный доход: D = max(I - E - O, 0).
2. Базовый лимит: L0 = min(0.30 × D, 30 000).
3. Коэффициент истории: 1.00 — платежи вовремя; 0.75 — истории нет; 0.40 — были просрочки.
4. Итоговый лимит L округляется вниз до ближайших 100 ₽.
5. Покупка проходит только при L ≥ 1 000 ₽ и сумме покупки не выше L.

Пример: доход 90 000 ₽, расходы 35 000 ₽, обязательства 10 000 ₽ дают свободный доход 45 000 ₽. Базовый лимит — 13 500 ₽. При отсутствии истории: 13 500 × 0,75 = 10 125 ₽, после округления — **10 100 ₽**.

Это условная учебная эвристика, а не банковская политика или реальная модель кредитного риска.

## Проверки

```bash
uv lock --check
uv run --locked --extra dev pytest
uv run --locked --extra dev ruff check src tests scripts
uv run --locked python scripts/generate_demo_data.py
uv run --locked python scripts/evaluate_demo_data.py
```

`data/demo_cases.csv` содержит 50 frozen synthetic regression cases с независимыми expected labels; `data/demo_cases_boundary.csv` добавляет девять граничных сценариев. Генератор создаёт только новые входные данные в `data/demo_cases.generated.csv` и не переписывает benchmark labels. Evaluator сравнивает оба frozen набора с фактическим результатом Risk Engine. Метрика означает только соответствие утверждённым учебным правилам, а не predictive accuracy или fairness.

Для проверки запущенного Docker-контейнера CI выполняет black-box smoke: health, каталог, assessment, четыре платежа, метрики и сохранность SQLite volume после перезапуска.

## Makefile

Часто используемые команды доступны через Makefile:

- `make install` — основное окружение с dev-инструментами.
- `make install-all` — все дополнительные модули.
- `make run` — запуск приложения.
- `make test` и `make lint` — проверки.
- `make lock` и `make check-lock` — обновление и проверка lock-файла.

## Docker

```bash
docker compose up --build
```

Приложение будет доступно на http://localhost:8000. Для сохранения счётчиков используется Docker volume. В образе зависимости устанавливаются из `uv.lock` в locked-режиме; Docker healthcheck проверяет приложение и соединение с SQLite.

## Database

SQLite access is implemented with Tortoise ORM. The existing `demo_events` table remains mapped and preserved. PR #21 added domain models for `users`, consented synthetic `demo_profiles`, `products`, underwriting applications/decisions, `orders`, `payment_plans`, `installments`, `wallets`, append-only `wallet_transactions`, and `payments`. Reminder Agent integration adds a `reminders` table with a unique `(installment_id, kind, channel)` key. SQLite uses WAL, foreign-key enforcement and a busy timeout. The transactional operations live in `src/splitlab/bnpl.py` and cover virtual wallet creation/top-up, order and four-installment plan creation from an approved application, and owner-scoped installment repayment with idempotency and atomic ledger/balance updates. `src/splitlab/reminders.py` persists a planned reminder only after rechecking the installment owner, current status, amount and due date; the database key makes retries idempotent and keeps in-app and Telegram records distinct.

**Important:** C1 authentication endpoints are implemented in main through PR #25: registration, login, /api/v1/auth/me, profile display-name update, admin user listing and versioned account disable. All protected requests reload the user and role from SQLite; disabling the account revokes existing access tokens. Public registration can create only role user; the first admin is seeded by an operator command. JWT is disabled without an explicitly configured secret. The wallet/order/payment and reminder domain services still do not have their public /api/v1 routes and are not yet used by the running UI. Reminder records are stored as pending drafts only; there is no scheduler or background Telegram delivery. The legacy Risk Engine uses whole RUB while new persistence uses kopecks, so the money boundary must be migrated before exposing the new domain operations. No real money or payment integrations are involved. A versioned database-migration workflow is also still required before evolving deployed schemas.

## API

| Метод | Путь | Назначение |
|---|---|---|
| GET | /api/health | Проверка приложения и доступности SQLite |
| GET | /api/products | Синтетический каталог |
| POST | /api/assess | Детерминированный расчёт и объяснение |
| POST | /api/simulate | Четыре платежа и задержки |
| GET | /api/metrics | Агрегированные счётчики событий |
| POST | /api/v1/auth/register | Регистрация обычного пользователя |
| POST | /api/v1/auth/login | Получение JWT Bearer token |
| GET | /api/v1/auth/me | Текущая авторизованная учётная запись |
| PATCH | /api/v1/users/me | Обновление псевдонима с version check |
| GET | /api/v1/admin/users | Список пользователей (admin only) |
| PATCH | /api/v1/admin/users/{user_id} | Отключение пользователя с audit log (admin only) |

## Общая файловая память AI

Общий контекст для участников и AI-помощников хранится в `docs/agent-context/`: текущее состояние, принятые решения, планы по Issues и стартовые prompts. Все AI-профили обязаны читать эти файлы перед работой. Правила обновления и источники истины описаны в [README общей памяти](docs/agent-context/README.md).

## Командные AI-агенты

В репозитории подготовлены пять профильных Copilot agents: Backend Engineer, Risk & Data Analyst, AI Integration Engineer, Frontend & Telegram UX и QA & DevOps Engineer. Профили лежат в .github/agents/.

Как запускать их в GitHub Copilot или подключать к другим AI-инструментам, как распределять задачи и передавать результаты между агентами — см. [протокол совместной работы](docs/TEAM_AGENT_PROTOCOL.md), [шаблон задачи](docs/AGENT_TASK_TEMPLATE.md) и [шаблон передачи](docs/AGENT_HANDOFF_TEMPLATE.md).

Каждому AI не предоставляется автоматический доступ к аккаунтам других участников: каждый участник отдельно подключает свой инструмент к репозиторию. Общая точка координации — GitHub Issues и Pull Requests.

## Команда и защита

См. [роли](docs/TEAM_ROLES.md), [архитектуру](docs/ARCHITECTURE.md), [сценарий защиты](docs/DEMO_SCRIPT.md), [безопасность](docs/SECURITY.md) и [дорожную карту](docs/ROADMAP.md).

## Принцип безопасности

Underwriter рассчитывает числовой лимит и решение; LLM может только сформулировать объяснение на основе уже рассчитанных значений. Legacy /api/assess не сохраняет финансовые входы. Auth использует Argon2-хеши паролей и JWT, подписываемый обязательным внешним секретом; роль и active flag читаются из БД при каждом запросе. SQLite хранит учётные записи, audit metadata, агрегированные события и учебные виртуальные доменные записи (кошельки/ledger/заказы/платежи); исходные финансовые I/E/O не сохраняются без отдельного opt-in. Реальные анкеты, займы и деньги не используются. Полный список ограничений — в docs/SECURITY.md.

## Целевая спецификация MVP

Утверждённая Product Owner целевая архитектура, схема БД и будущий API v1 находятся в [docs/mvp-spec/](docs/mvp-spec/README.md). Это целевое состояние, а не утверждение, что все функции уже реализованы. Реализации C1/C2/C5 и доменных модулей пока нет.
