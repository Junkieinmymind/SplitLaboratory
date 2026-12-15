# Frontend v1 — пользовательский кабинет

Интегрировано в main через PR #28 от 13.12.2026.

## Что подключено

Основной static HTML/CSS/JS интерфейс использует реальные защищённые API v1, а не контрактные fixtures:

| Пользовательское действие | Runtime endpoint |
|---|---|
| Регистрация / вход / профиль сессии | POST /api/v1/auth/register, POST /api/v1/auth/login, GET /api/v1/auth/me |
| Виртуальный баланс | GET /api/v1/wallets/me |
| Пополнение учебного баланса | POST /api/v1/wallets/me/topup |
| Журнал кошелька | GET /api/v1/wallets/me/transactions |
| Каталог | GET /api/v1/products |
| Предварительный лимит | POST /api/v1/underwriting/me/limit |
| Заявка / решение / учебный заказ / график | POST /api/v1/underwriting/applications |
| История заказов | GET /api/v1/orders |
| Платежи пользователя | GET /api/v1/installments |
| Ручное учебное погашение | POST /api/v1/installments/{installment_id}/pay |
| Актуальные напоминания | GET /api/v1/reminders |

## Поведение и безопасность

- Bearer token хранится только в памяти JavaScript текущей вкладки. После перезагрузки пользователь входит снова.
- Синтетический профиль отправляется в заявке с profile_storage_consent=false; доход, расходы и обязательства не сохраняются в БД.
- UI не содержит собственную копию риск-формулы. Лимит и решение получает от backend.
- Суммы отдаются API как строки с двумя знаками после запятой. Клиент форматирует их только для отображения.
- Top-up использует уникальный idempotency key в теле запроса и повторно использует его после сетевой ошибки для той же суммы.
- Погашение отправляется без суммы: backend получает сумму и статус из своей БД. Для платежа используется стабильный idempotency key в пределах текущей сессии.
- Успешная операция перечитывает wallet/ledger/installments с backend; optimistic balance mutation не используется.
- Для кабинета используются активные inapp-напоминания. Источник сводки по всем платежам — GET /api/v1/users/me/summary. Анкета сохраняется отдельно в разделе профиля по явному согласию.
- Ошибки 401/403/404/409/422 и network errors показываются пользователю; 401 завершает текущую сессию.

## Локальный запуск

`uv run --locked python -m splitlab` или `docker compose up --build`. Для Telegram см. [настройку бота](TELEGRAM.md).

CI запускает scripts/profile_smoke.py с подменой данных и scripts/browser_smoke.py с настоящим локальным API, Chrome и отдельной SQLite. Первый проверяет согласие и отзыв, второй проходит покупку и четыре платежа.
