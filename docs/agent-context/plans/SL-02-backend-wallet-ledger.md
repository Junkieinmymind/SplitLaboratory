# План SL-02 — Backend: учебные счета и журнал платежей

- Человек-владелец: @Ksenia-chop
- AI-профиль: `.github/agents/backend-engineer.agent.md`
- GitHub Issue: [#2](https://github.com/Junkieinmymind/SplitLaboratory/issues/2)
- Статус плана: подготовительный; схема требует одобрения Product Owner.

## Контекст

PR #10 вводит Tortoise ORM для текущей таблицы DemoEvent. Ветка `feature/agent-shared-memory` основана на этой ORM-ветке. PR #10 ещё не merged. Новые сущности ещё не созданы.

## Предлагаемая модель

- DemoAccount: synthetic demo account, integer RUB balance, created_at.
- Purchase: account relation, fictional product reference, total_amount, idempotency key.
- Installment: purchase relation, sequence 1..4, amount, due_date, paid_at, status.
- LedgerEntry: account relation, signed integer delta, entry type, unique idempotency key, created_at.

Названия и поля — предложение для обсуждения, а не утверждённый контракт.

## Обязательные свойства

- Все суммы хранятся целыми числами в рублях; не использовать float.
- Сумма четырёх installment точно равна total_amount.
- Создание покупки, графика и ledger записей — в одной транзакции.
- Идемпотентность enforced базой и проверяется тестами.
- Баланс не может стать отрицательным.
- Существующая таблица demo_events и агрегированные метрики остаются доступными.
- Новые миграции должны быть версионируемыми и безопасными; не удалять существующие данные.
- Только синтетические данные, никаких реальных финансовых анкет.

## Первый результат от агента

Комментарий в Issue #2 с:
1. ER-эскизом и кардинальностями связей.
2. Полями запросов/ответов будущего API с примерами JSON.
3. Транзакционными границами и идемпотентностью.
4. Подходом к миграциям для Tortoise ORM.
5. Списком файлов и тестов, которые изменятся.

Кодирование начинается после одобрения схемы Product Owner и согласования API с AI Engineer и Frontend.
