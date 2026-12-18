# План SL-04 — AI Integration: Reminder Agent

- Человек-владелец: @KotesNaiomnik
- AI-профиль: `.github/agents/ai-integration-engineer.agent.md`
- GitHub Issue: [#4](https://github.com/Junkieinmymind/SplitLaboratory/issues/4)
- Статус плана: чистая логика Reminder Agent включена в main через PR #20;
  модель `Reminder` и persistence service добавлены в backend PR #23. API и веб подключены через #27 и #28. Доставка по подписке добавлена в #42.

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
- Backend сверяет сроки. Агент берёт готовый статус просрочки.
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

- `scheduled_for` = инъектированный `now`, приведённый к UTC при создании черновика.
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

Историческое замечание до аудита 16 декабря. В исходном окружении на Windows пакет `tzdata` в lock-файле отсутствует, и
существующие тесты `test_api.py`/`test_e2e_smoke.py` с Tortoise требуют его
присутствия в venv (`ZoneInfoNotFoundError: 'UTC'`). Я установил `tzdata` только в
локальный venv для прогона; проект, `pyproject.toml` и `uv.lock` не менялись. CI
выполняется на `ubuntu-latest`, где системный tzdata доступен. Это ограничение
окружения, не связанное с изменениями Reminder Agent.

В аудите добавлены зависимость tzdata для win32 и проверка на windows-latest. Ручная установка при запуске через uv больше не нужна.

## Передача после интеграции

Ядро и хранение напоминаний вошли в main через #20 и #23. Чтение через API добавлено в #27, веб-интерфейс в #28. По #4 сверить оставшиеся критерии с тестами. Веб проверяет @susejjj, Telegram UX ведёт @Junkieinmymind. В совместном режиме проверять доставку по подписке. Не подключать рассылку без согласия.

## Передача #4, 17 декабря 2026

В пакете для проверки конфигурация окна находится в `config.py` и `.env.example`.
`timeline.sync_schedule` передаёт одно окно выборке и агенту. Два дня остаются
демонстрационным значением до решения PO. Метка сверки в UTC сохраняется при
повторе. Добавлены тесты границ в `tests/test_timeline.py` и тесты конфигурации
и сериализации в `tests/test_reminders.py`. Контракт Telegram отделён от доставки.
Следующий шаг — запуск тестов с зависимостями проекта и ревью Backend.
