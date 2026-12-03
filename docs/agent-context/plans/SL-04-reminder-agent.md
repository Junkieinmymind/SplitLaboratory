# План SL-04 — AI Integration: Reminder Agent

- Человек-владелец: @KotesNaiomnik
- AI-профиль: `.github/agents/ai-integration-engineer.agent.md`
- GitHub Issue: [#4](https://github.com/Junkieinmymind/SplitLaboratory/issues/4)
- Статус плана: целевой контракт Reminder Agent описан в `docs/mvp-spec/DATABASE.md` и `API.md`; чистая логика может быть реализована до появления persistence.

## Цель

Добавить Reminder Agent, который обнаруживает приближение срока или просрочку по фактическим данным приложения и создаёт корректное учебное напоминание.

## Целевой входной контракт

Использовать модель `installments` и `reminders` из `docs/mvp-spec/DATABASE.md` и target endpoints из `docs/mvp-spec/API.md`. Напоминание опирается на installment_id, user_id/demo recipient, due_date, amount_minor, фактический backend status и канал. Уникальность — `(installment_id, kind, channel)`. Не вычислять статус overdue независимо в UI/LLM и не придумывать даты или суммы.

## Логика и границы

- Время тестируется через переданный clock/now, не через ожидание реального календаря.
- Просрочка вычисляется детерминированным кодом по due_date и статусу.
- LLM может только переформулировать уже подготовленный текст; не генерирует суммы, даты, статусы и решения.
- Повторная обработка события не создаёт дубли.
- Тесты не отправляют реальные Telegram-сообщения; отправка включается только с явным токеном.
- Без GigaChat используется безопасный шаблон.

## Реализация

Сначала реализовать чистую детерминированную функцию формирования reminder payload по явно переданным полям backend status/due_date и injected clock, без сетевых вызовов. Добавить тесты upcoming/overdue/paid/cancelled, повторного запуска, уникальности по каналу и template fallback. После появления моделей/backend endpoints интегрировать в persistence через существующие Issues #2/#4. Не ждать повторного согласования уже утверждённого target contract и не отправлять реальные Telegram-сообщения.
