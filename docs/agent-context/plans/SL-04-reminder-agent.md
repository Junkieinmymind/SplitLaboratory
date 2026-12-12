# План SL-04 — AI Integration: Reminder Agent

- Человек-владелец: @KotesNaiomnik
- AI-профиль: `.github/agents/ai-integration-engineer.agent.md`
- GitHub Issue: [#4](https://github.com/Junkieinmymind/SplitLaboratory/issues/4)
- Статус плана: чистая логика Reminder Agent включена в main через PR #20;
  модель `Reminder` и persistence service добавлены в backend PR #23. Public API,
  frontend integration и доставка остаются следующими этапами.

## Цель

Добавить Reminder Agent, который обнаруживает приближение срока или просрочку по
фактическим данным приложения и создаёт корректное учебное напоминание.

## Целевой входной контракт

Использовать модель `installments` и `reminders` из `docs/mvp-spec/DATABASE.md` и
target endpoints из `docs/mvp-spec/API.md`. Напоминание опирается на installment_id,
user_id/demo recipient, due_date, amount_minor, фактический backend status и канал.
Уникальность — `(installment_id, kind, channel)`. Не вычислять статус overdue
независимо в UI/LLM и не придумывать даты или суммы.

## Логика и границы

- Время тестируется через переданный clock/now, не через ожидание реального календаря.
- Просрочка вычисляется детерминированным кодом по due_date и статусу.
- LLM может только переформулировать уже подготовленный текст; не генерирует суммы,
  даты, статусы и решения.
- Повторная обработка события не создаёт дубли.
- Тесты не отправляют реальные Telegram-сообщения; отправка включается только с
  явным токеном.
- Без GigaChat используется безопасный шаблон.

## Что выполнено (Issue #4)

- Новый модуль `src/splitlab/reminders.py` с чистой детерминированной логикой.
- Детерминированное различение `upcoming` / `overdue`:
  - `pending` и `0 <= (due_date - today) <= upcoming_window_days` → `upcoming`;
  - `overdue` только по backend-статусу (дата не является доказательством
    просрочки);
  - `pending` с прошедшей `due_date` → противоречие `status_due_date_conflict`,
    напоминание не создаётся, статус не подменяется молча;
  - `due_date` вне окна → пропуск `outside_upcoming_window`.
- Обработка `paid`, `paid_late`, `cancelled` и неизвестных статусов — напоминание
  не создаётся (безопасный пропуск).
- Идемпотентность: ключ `(installment_id, kind, channel)` доступен вызывающей
  стороне и закреплён DB constraint в модели `Reminder`; `persist_reminder()`
  повторно проверяет owner/status/amount/due_date до создания записи.
- Шаблонный текст из безопасных фактов (сумма и дата).
- Необязательный GigaChat, который только перефразирует шаблон.
- Окно `upcoming_window_days` — обязательный явный параметр без выдуманного
  производственного значения.
- Часы передаются явно (`now`); скрытого `datetime.now()` в бизнес-логике нет.

## Решения, зафиксированные в коде

- `scheduled_for` = инъектированный `now`, приведённый к UTC (provisional, требует
  подтверждения Backend).
- LLM получает только `kind`, отформатированную сумму, дату и подготовленный текст;
  идентификаторы и персональные данные не передаются.
- Ответ LLM считается недоверенным: пустой ответ, отсутствие credentials, ошибка,
  а также новые числа (кроме суммы/даты фактов) → безопасный шаблон.
- TLS-проверка сохраняется (`verify_ssl_certs=True`); токены и prompt не логируются.

## Изменённые файлы

- `src/splitlab/reminders.py` — детерминированный Reminder Agent и `persist_reminder()`.
- `tests/test_reminders.py` — 29 детерминированных unit-тестов и integration test для БД/idempotency/ownership/stale facts.
- `docs/AI_REMINDER_AGENT.md` — контракт, границы LLM, credentials.
- `docs/agent-context/plans/SL-04-reminder-agent.md` — этот план.

В persistence PR добавлена модель `Reminder` в `models.py`; legacy `agents.py`, `explanations.py`, `config.py`, `risk.py`, API routers и frontend не изменялись.

## Тесты

Файл `tests/test_reminders.py` покрывает: upcoming внутри окна, overdue по
backend-статусу, `paid`/`paid_late`/`cancelled`, неизвестный статус, границу окна
(ровно и на день позже), дату до/после окна, совпадение текущей даты и `due_date`,
повторную обработку, два канала, согласованность ключа, шаблонный fallback без
credentials, успешный mock GigaChat, пустой ответ, ошибку вызова, некорректный/
противоречивый текст и неизменность суммы/даты/статуса/идентификаторов.

## Проверки

Все команды выполнены в ветке `feature/SL-reminder-agent` (Windows, локально,
uv 0.13.13, Python 3.12.16):

- `uv lock --check` — успешно (exit 0).
- `uv run --locked --extra dev ruff check src tests scripts` — `All checks passed!`.
- `uv run --locked --extra dev pytest` — `57 passed, 1 warning`.
- `git diff --check` — без замечаний.

Примечание об окружении: на Windows пакет `tzdata` в lock-файле отсутствует, и
существующие тесты `test_api.py`/`test_e2e_smoke.py` с Tortoise требуют его
присутствия в venv (`ZoneInfoNotFoundError: 'UTC'`). Я установил `tzdata` только в
локальный venv для прогона; проект, `pyproject.toml` и `uv.lock` не менялись. CI
выполняется на `ubuntu-latest`, где системный tzdata доступен. Это ограничение
окружения, не связанное с изменениями Reminder Agent.

## Открытые вопросы к Backend и Frontend (Issue #4)

1. Backend: каким полем/состоянием выражается отменённый платёж, если `cancelled`
   отсутствует в enum `installments` (например, `orders.status == "cancelled"`)?
2. Backend/Product Owner: какое значение `upcoming_window_days` утверждено и где оно
   конфигурируется?
3. Backend: какое точное правило `scheduled_for`?
4. Backend: persistence-механизм и место `UNIQUE(installment_id, kind, channel)`.
5. Frontend: какие поля in-app напоминания нужны интерфейсу?
6. Frontend: какие данные нужны Telegram-клиенту для последующей интеграции?

## Ограничения

- Persistence pending reminders реализована в PR #23. API `/api/v1/reminders`,
  подключение к UI и фоновая/реальная отправка пока не реализованы (Backend/Frontend).
- D2 (автосписание, virtual clock) и D5 (фоновая отправка Telegram) не затрагивались.
- Заблокированы до ответа Backend: точное правило `scheduled_for`, источник статуса
  `cancelled`, производственное значение `upcoming_window_days`.

## Следующий шаг

Согласовать открытые вопросы в Issue #4 с @Ksenia-chop (Backend) и @LirikaLis
(Frontend). Следующий шаг — добавить owner-scoped API `/api/v1/reminders` после Auth и подключить UI. Delivery/scheduler не запускать без отдельного согласованного контракта.


## Интеграционный статус

PR #20 перенаправлен на `main` 12.12.2026 после интеграции backend foundation PR #21. Перед слиянием обязателен повторный CI уже на актуальной базе `main`; само слияние этого чистого Reminder Agent core не закрывает Issue #4, поскольку persistence, API и интеграция остаются отдельными этапами.
