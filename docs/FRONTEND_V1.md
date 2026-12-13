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
| Предварительный лимит | GET /api/v1/underwriting/me/limit |
| Заявка / решение / учебный заказ / график | POST /api/v1/underwriting/applications |
| История заказов | GET /api/v1/orders |
| Платежи пользователя | GET /api/v1/installments |
| Ручное учебное погашение | POST /api/v1/installments/{installment_id}/pay |
| Черновики напоминаний | GET /api/v1/reminders |

## Поведение и безопасность

- Bearer token хранится только в памяти JavaScript текущей вкладки. После перезагрузки пользователь входит снова.
- Синтетический профиль отправляется в заявке с profile_storage_consent=false; доход, расходы и обязательства не сохраняются в БД.
- UI не содержит собственную копию риск-формулы. Лимит и решение получает от backend.
- Суммы отдаются API как строки с двумя знаками после запятой. Клиент форматирует их только для отображения.
- Top-up использует уникальный idempotency key в теле запроса и повторно использует его после сетевой ошибки для той же суммы.
- Погашение отправляется без суммы: backend получает сумму и статус из своей БД. Для платежа используется стабильный idempotency key в пределах текущей сессии.
- Успешная операция перечитывает wallet/ledger/installments с backend; optimistic balance mutation не используется.
- Reminders отображаются только если уже сохранены backend. Отсутствие записей — нормальный empty state; автоматическая генерация и доставка не изображаются как работающие.
- Ошибки 401/403/404/409/422 и network errors показываются пользователю; 401 завершает текущую сессию.

## Локальный запуск

1. Скопируй .env.example в .env.
2. Сгенерируй секрет: python -c "import secrets; print(secrets.token_urlsafe(48))".
3. Запиши значение в AUTH_JWT_SECRET (не менее 32 символов). Не коммить файл .env.
4. Запусти приложение через uv run --locked uvicorn splitlab.api:app --reload или docker compose up --build.

Без настроенного AUTH_JWT_SECRET регистрация и вход намеренно возвращают AUTH_NOT_CONFIGURED; слабый общий секрет не используется.

## Проверки и незавершённое

- tests/test_frontend.py проверяет выдачу HTML/JS/CSS, ключевые route bindings и запрет browser storage для токена/финансового профиля.
- Backend integration tests покрывают реальные HTTP auth/wallet/underwriting/payment flows.
- Для браузерного E2E через настоящий Chromium в текущем CI пока нет отдельной Playwright job.
- Список напоминаний read-only. Публичный trigger создания, scheduler и Telegram delivery не реализованы.
