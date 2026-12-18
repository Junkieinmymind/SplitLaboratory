# SplitLab — BNPL Learning Ecosystem

**SplitLab** — учебный BNPL-прототип: маркетплейс вымышленных товаров, прозрачный расчёт демонстрационного лимита, объяснение результата и график из четырёх платежей с изменяемым интервалом.

[Обе анкеты и статус тестирования](docs/SBER2_ACCEPTANCE.md#опросники-пользовательского-исследования) · [Результаты исследования ЦА по 69 анкетам](docs/AUDIENCE_RESEARCH.md)

> Только образовательный проект. Здесь нет реальных займов, кредитного скоринга, списаний или платёжных интеграций. Используйте исключительно синтетические данные.

[Критерии защиты](docs/SBER2_ACCEPTANCE.md) · [Показ за пять минут](docs/DEMO_SCRIPT.md) · [Отчёт QA](docs/QA_E2E_REPORT.md) · [Карта проекта](docs/PROJECT_BOARD.md)

[Карта проекта, зависимости и журнал изменений](docs/PROJECT_BOARD.md)

[Открыть SplitLab](https://splitlab-production.up.railway.app/) · [Бот в Telegram](https://t.me/SplitLaboratoryDemoBot) · [Результаты аудита](docs/AUDIT.md)

## Что уже реализовано

- Веб-интерфейс (static HTML/CSS/JS): авторизация, виртуальный кошелёк, каталог, заявка и решение, история заказов, график из четырёх платежей, учебное погашение, ledger history и сводка взносов и актуальные напоминания.
- Детерминированный underwriting на Python и отдельный explainability-слой.
- GigaChat помогает объяснить решение. В API v1 лимит рассчитывает Python напрямую. Для отдельного маршрута `/api/assess` доступен LangGraph.
- Шаблонный fallback — приложение запускается даже без API-ключа.
- Симулятор распределяет сумму ровно на четыре платежа и показывает даты/задержки.
- FastAPI, SQLite и Tortoise ORM: помимо demo_events, реализованы доменные модели виртуального кошелька, ledger, заказов, графиков, installments, payments, reminders и audit log. C1 Auth (Argon2/JWT, DB-backed роли и admin audit) и защищённые BNPL API v1 маршруты объединены в одном backend-контуре. Новые API покрывают каталог, limit quote, заявки, покупки, графики, погашения, историю операций и чтение напоминаний.
- Reminder Agent: детерминированное формирование предстоящих/просроченных напоминаний, безопасный шаблонный fallback, опциональное перефразирование GigaChat и идемпотентное хранение по платежу/типу/каналу. В кабинете появляются напоминания за два дня и при просрочке. В совместном режиме бот поддерживает добровольную подписку.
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
uv run --locked python -m splitlab
```

Открой http://127.0.0.1:8000. Документация API: http://127.0.0.1:8000/docs.

Активация виртуального окружения вручную не требуется: `uv run` использует проектное окружение `.venv`.

[Резервное копирование SQLite и восстановление в отдельный файл](docs/BACKUP.md)

Для локальной демонстрации достаточно команды запуска из корня проекта с установленным uv. Она читает `.env`. В режиме development без секрета создаётся случайный ключ в памяти процесса. После перезапуска войди заново. Учебные аккаунты и баланс остаются в SQLite. При занятом порте добавь `--port 8001`.

## Демонстрация без токена

```bash
uv run --locked python -m splitlab.showcase
```

Команда печатает семь шагов примера. [Сценарий показа](docs/DEMO_SCRIPT.md) объясняет, как проверить отдельную настоящую учебную покупку через кабинет.

## Запуск внутри Telegram

Пользователю достаточно открыть личный чат с ботом, отправить `/start` и нажать **Открыть SplitLab**. Внутри Telegram откроется компактная версия сайта. Для входа нужен учебный аккаунт SplitLab. Бот не запрашивает пароль в переписке.

Владелец сервера один раз настраивает бота и публичный HTTPS-адрес. [Инструкция по запуску и проверке](docs/TELEGRAM.md).

```bash
uv run --locked --extra telegram python -m splitlab --telegram
```

## Полная установка дополнительных модулей

Чтобы установить инструменты разработки, GigaChat/LangGraph и Telegram-бота:

```bash
uv sync --locked --all-extras
cp -n .env.example .env
```

Скопируй .env.example в .env. Для новых auth endpoints сгенерируй AUTH_JWT_SECRET командой python -c "import secrets; print(secrets.token_urlsafe(48))" и сохрани секрет только в локальном .env или secret store; минимум 32 символа. Для production задай SPLITLAB_ENV=production. Максимум учебного пополнения задаётся WALLET_MAX_TOPUP_MINOR (по умолчанию 10000000 копеек = 100000.00 ₽). Укажи GIGACHAT_CREDENTIALS при наличии разрешённого ключа API; без него Explainer использует шаблонный fallback. Для Telegram задай TELEGRAM_BOT_TOKEN.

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

Для проверки запущенного Docker-контейнера CI выполняет black-box smoke: health, legacy assessment/simulation, authenticated BNPL v1 (register/login, wallet top-up, underwriting, order, четыре installments, repayment, payments и ledger), а затем перезапускает контейнер с тем же SQLite volume и проверяет сохранность данных и idempotency.

## Makefile

Часто используемые команды доступны через Makefile:

- `make install` — основное окружение с dev-инструментами.
- `make install-all` — все дополнительные модули.
- `make run` — запуск приложения.
- `make test` и `make lint` — проверки.
- `make lock` и `make check-lock` — обновление и проверка lock-файла.

## Docker

Compose публикует порт только на 127.0.0.1. Для локального запуска секрет создаётся на один процесс. Для постоянных сессий задай AUTH_JWT_SECRET в .env. Если порт занят, установи SPLITLAB_PORT=8001.

```bash
docker compose up --build
```

Приложение будет доступно на http://localhost:8000. Именованный том хранит SQLite с аккаунтами, заказами и учебными операциями. В образе зависимости устанавливаются из `uv.lock` в locked-режиме; Docker healthcheck проверяет приложение и соединение с SQLite.

## Database

SQLite access is implemented with Tortoise ORM. The existing `demo_events` table remains mapped and preserved. PR #21 added domain models for `users`, consented synthetic `demo_profiles`, `products`, underwriting applications/decisions, `orders`, `payment_plans`, `installments`, `wallets`, append-only `wallet_transactions`, and `payments`. Reminder Agent integration adds a `reminders` table with a unique `(installment_id, kind, channel)` key. SQLite uses WAL, foreign-key enforcement and a busy timeout. The transactional operations live in `src/splitlab/bnpl.py` and cover virtual wallet creation/top-up, order and four-installment plan creation from an approved application, and owner-scoped installment repayment with idempotency and atomic ledger/balance updates. `src/splitlab/reminders.py` persists a planned reminder only after rechecking the installment owner, current status, amount and due date; the database key makes retries idempotent and keeps in-app and Telegram records distinct.

**API v1 и границы использования:** C1 Auth реализован (Argon2/JWT, DB-backed role/active checks, operator-only admin seed). Защищённые BNPL v1 endpoints используют DB-backed identity и не принимают user_id от клиента. Доступны виртуальный кошелёк и ограниченное идемпотентное пополнение, каталог, расчёт лимита в копейках, заявки и решения, создание заказа с четырьмя платежами, ручное учебное погашение из виртуального баланса, ledger/payment history и чтение напоминаний. C2 synthetic profile сохраняется только с явным opt-in; отзыв согласия удаляет запись профиля и оставляет только audit metadata. C5 блокирует новую заявку, если backend уже установил status=overdue; дата сама по себе не меняет статус. Внешний money формат — string с двумя знаками, внутренний — integer kopecks. Legacy /api/assess оставлен без изменений и по-прежнему принимает целые рубли; новая v1 использует отдельный minor-unit Risk Engine. Legacy /api/* сохранён для обратной совместимости. PR #28 merged в main 13.12.2026: основной веб-путь использует защищённые /api/v1 endpoints. Статусы обновляются при работе с графиком и заявками. В режиме --telegram включается проверка подписок раз в минуту. Нет реальных денег и платёжных интеграций. Для существующих баз доступен [переход на версию 1 на отдельной копии](docs/SQLITE_V1.md).

## Вход и синхронизация

При перезагрузке вкладки приложение проверяет токен из `sessionStorage`. Если сервер временно недоступен, нажми «Повторить вход». Кнопка «Забыть сеанс» удаляет локальный токен. После закрытия Mini App может потребоваться вход в тот же аккаунт. Анкета хранится на сервере только с согласия пользователя.

Возврат в приложение и кнопка «Обновить» запрашивают актуальные данные. В двух постоянно открытых окнах используй ручное обновление. По умолчанию между взносами семь дней. Изменение интервала не меняет оплаченные взносы. После первой оплаты удалить заявку нельзя.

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
| GET | /api/v1/users/me/summary | Сводка платежей по всем страницам |
| POST | /api/v1/auth/telegram | Вход после привязки в настроенном Mini App |
| GET / POST / DELETE | /api/v1/users/me/telegram | Привязка и отвязка Telegram |
| GET | /api/v1/users/me/profile | Личный псевдоним, версия и сохранённая учебная анкета |
| PATCH | /api/v1/users/me | Псевдоним, сохранение анкеты с согласием или её удаление с проверкой версии |
| POST | /api/v1/underwriting/me/limit | Разовый расчёт по трём суммам в теле запроса без сохранения |
| GET | /api/v1/admin/users | Список пользователей (admin only) |
| PATCH | /api/v1/admin/users/{user_id} | Отключение пользователя с audit log (admin only) |
| GET | /api/v1/clock/me | Персональная учебная дата |
| POST | /api/v1/clock/me/advance, /api/v1/clock/me/reset | Перевод часов и возврат к текущей дате с проверкой версии |
| GET | /api/v1/admin/analytics | Сводка пилота для администратора |
| GET | /api/v1/wallets/me | Собственный виртуальный баланс |
| GET | /api/v1/wallets/me/transactions | Собственный ledger с фильтром kind и пагинацией |
| POST | /api/v1/wallets/me/topup | Идемпотентное учебное пополнение с верхним пределом |
| GET | /api/v1/products | Каталог с category/price_min/price_max/q и пагинацией |
| GET | /api/v1/products/{product_id} | Карточка активного товара |
| GET / POST | /api/v1/products/custom | Список и создание личных учебных товаров |
| POST | /api/v1/admin/products | Создание товара администратором |
| PATCH | /api/v1/admin/products/{product_id} | Изменение товара администратором с проверкой версии |
| GET | /api/v1/underwriting/me/limit | Текущий учебный лимит |
| POST | /api/v1/underwriting/applications | Заявка, решение и одобренный заказ/план |
| GET | /api/v1/underwriting/applications | Собственные заявки |
| GET | /api/v1/underwriting/applications/{application_id} | Собственная заявка |
| DELETE | /api/v1/underwriting/applications/{application_id} | Удаление своей заявки до оплаты |
| GET | /api/v1/orders/{order_id}, /api/v1/payment-plans/{plan_id} | Подробности заказа или графика |
| PATCH | /api/v1/payment-plans/{plan_id}/interval | Изменение интервала будущих взносов от 1 до 365 дней с проверкой версии |
| GET | /api/v1/orders, /api/v1/payment-plans | Собственные заказы и графики |
| GET | /api/v1/installments | Собственные платежи по графику |
| POST | /api/v1/installments/{installment_id}/pay | Ручное виртуальное погашение с Idempotency-Key |
| GET | /api/v1/payments | История собственных погашений |
| GET | /api/v1/reminders, /api/v1/reminders/{reminder_id} | Собственные pending/прочие reminder-записи |
| GET | /api/v1/admin/risk-rules | Read-only параметры учебной риск-модели (admin only) |

## Общая файловая память AI

Общий контекст для участников и AI-помощников хранится в `docs/agent-context/`: текущее состояние, принятые решения, планы по Issues и стартовые prompts. Все AI-профили обязаны читать эти файлы перед работой. Правила обновления и источники истины описаны в [README общей памяти](docs/agent-context/README.md).

## Командные AI-агенты

В команде четыре участника и шесть профилей в `.github/agents/`. @Junkieinmymind ведёт продукт и Telegram UX, @susejjj отвечает за Frontend и Risk & Data, @KotesNaiomnik за Backend и AI Integration, @kraxmal123097 за QA и DevOps.

Начните с [инструкции для команды](docs/TEAM_START.md) и [таблицы задач и ревью](docs/TEAM_ROLES.md). Для браузера выбирайте [Frontend](.github/agents/frontend.agent.md), для бота выбирайте [Telegram UX](.github/agents/telegram-ux.agent.md).

Как запускать их в GitHub Copilot или подключать к другим AI-инструментам, как распределять задачи и передавать результаты между агентами — см. [протокол совместной работы](docs/TEAM_AGENT_PROTOCOL.md), [шаблон задачи](docs/AGENT_TASK_TEMPLATE.md) и [шаблон передачи](docs/AGENT_HANDOFF_TEMPLATE.md).

Каждому AI не предоставляется автоматический доступ к аккаунтам других участников: каждый участник отдельно подключает свой инструмент к репозиторию. Общая точка координации — GitHub Issues и Pull Requests.

## Команда и защита

См. [роли](docs/TEAM_ROLES.md), [архитектуру](docs/ARCHITECTURE.md), [сценарий защиты](docs/DEMO_SCRIPT.md), [безопасность](docs/SECURITY.md) и [дорожную карту](docs/ROADMAP.md).

## Принцип безопасности

Underwriter v1 рассчитывает лимит в копейках; LLM может только объяснить уже полученный результат. Legacy /api/assess не сохраняет финансовые входы. Auth использует Argon2-хеши и JWT с обязательным внешним секретом; роль и active flag читаются из БД при каждом защищённом запросе. C2 demo profile сохраняется только после явного opt-in и удаляется при отзыве согласия; без opt-in финансовые I/E/O остаются только в текущем расчёте. SQLite также хранит учебные виртуальные кошельки/ledger/заказы/планы/платежи и аудит; это не реальные деньги. Полный список ограничений — в docs/SECURITY.md.

## Целевая спецификация MVP

[Спецификация MVP](docs/mvp-spec/README.md) описывает целевые контракты. В main уже есть C1 Auth, C2 opt-in, C5, API v1 и веб-интерфейс. Подробности и ограничения собраны в [текущем состоянии](docs/agent-context/CURRENT_STATE.md).

## Учебный календарь и проверка релиза

В кабинете можно перейти на один или семь дней вперёд. Учебная дата сохраняется для каждого аккаунта. Изменение срока влияет на взносы и напоминания. Для повторной демонстрации с текущей даты создайте новый учебный аккаунт.

- [Проверка часов](docs/PERSONAL_CLOCK.md) и [переход старой базы](docs/SQLITE_V1.md)
- [Бэкапы Railway](docs/BACKUP.md) и [проверка Telegram](docs/TELEGRAM.md)
- REMINDER_UPCOMING_WINDOW_DAYS задаёт окно напоминаний в приложении. По умолчанию оно равно двум дням.
- При отсутствии GIGACHAT_CREDENTIALS объяснения создаются по шаблонам. Решение принимает Python.
