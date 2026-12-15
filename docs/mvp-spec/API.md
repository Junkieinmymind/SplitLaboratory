# Целевой REST API SplitLab v1

> Статус: утверждённый целевой API-контракт. Текущие endpoints сохраняются до реализации и миграции.

## 1. Общие правила

- Новые доменные endpoints размещаются под /api/v1.
- Текущий прототип продолжает обслуживать /api/health, /api/products, /api/assess, /api/simulate и /api/metrics. Эти маршруты не удалять и не объявлять deprecated, пока v1 не покрывает их функциональность и frontend/CI не переведены.
- JSON поля — snake_case. Пути — lower-case, сегменты через дефис.
- В БД деньги хранятся в целых minor units. Во внешнем API деньги — строки с двумя знаками после точки, например "10100.00". Float для денег запрещён.
- Даты: YYYY-MM-DD. Datetime: RFC 3339 UTC с Z.
- Null означает отсутствие/неизвестность, не подменять нулём.
- Списки используют page (>= 1), page_size (1..100, default 20), total. Фильтрация до пагинации; пустой результат — 200 и items=[].
- PATCH и изменяющие команды используют version. Несовпадение — 409 VERSION_CONFLICT.
- Все защищённые маршруты проверяют пользователя и владельца объекта на сервере. Чужой объект — 404; отсутствие необходимой роли — 403.
- Ошибки имеют единый envelope; наружу не отдавать сырой FastAPI detail.

Пример ошибки:

{
  "error": {
    "code": "VERSION_CONFLICT",
    "message": "Объект изменён другим действием",
    "details": {"expected_version": 2, "actual_version": 3},
    "request_id": "req-example"
  }
}

Каждый ответ должен содержать X-Request-ID. Этот стандарт внедряется вместе с middleware/exception handlers и тестами.

## 2. Предложенные коды ошибок

| Код | HTTP | Смысл |
|---|---:|---|
| VALIDATION_ERROR | 422 | некорректный запрос |
| UNAUTHORIZED | 401 | нет или истёк токен |
| FORBIDDEN | 403 | недостаточно прав |
| NOT_FOUND | 404 | объекта нет или он принадлежит другому пользователю |
| EMAIL_EXISTS / USERNAME_EXISTS | 409 | логин уже используется |
| VERSION_CONFLICT | 409 | устаревшая версия объекта |
| INSUFFICIENT_FUNDS | 409 | недостаточно виртуального баланса |
| IDEMPOTENCY_CONFLICT | 409 | ключ использован для другой операции |
| OVERDUE_ACTIVE (reason code) | 201 business result | заявка отклонена по отдельному eligibility-правилу C5; это не transport error |
| PRODUCT_INACTIVE | 422 | товар снят с продажи |
| RULE_KEY_UNKNOWN | 404 | ключ риска не разрешён |
| PROFILE_CONSENT_REQUIRED | 422 | пользователь запросил сохранение профиля без opt-in |

HTTP 201 для underwriting application означает, что заявка создана и по ней записан business result, в том числе rejected. При OVERDUE_ACTIVE заявка может сохраняться как rejected, но order и payment plan не создаются.

## 3. Авторизация — APPROVED C1

| Метод/путь | Роль | Назначение |
|---|---|---|
| POST /api/v1/auth/register | guest | создать user, без публичной регистрации admin |
| POST /api/v1/auth/login | guest | выдать краткоживущий JWT Bearer token |
| GET /api/v1/auth/me | user/admin | текущая identity и минимальные поля профиля |
| PATCH /api/v1/users/me | user | изменить псевдоним или opt-in параметры; version обязателен |
| GET /api/v1/admin/users | admin | список demo-учётных записей |
| PATCH /api/v1/admin/users/{user_id} | admin | отключение учётной записи; version и audit обязательны |

Реализация C1 (PR #25, merged 12.12.2026): PyJWT + pwdlib/Argon2; пароль хранится только как Argon2 hash и никогда не возвращается. JWT использует фиксированный HS256, issuer splitlab, обязательные claims sub/iss/iat/exp/jti и настраиваемый TTL (по умолчанию 60 минут). Секрет AUTH_JWT_SECRET берётся только из environment/secret store, минимум 32 символа; default key отсутствует. Без секрета локальные auth endpoints отвечают 503, а SPLITLAB_ENV=production|prod|public запрещает запуск приложения.

Регистрация принимает username, password (12–128 символов) и необязательный display_name; username нормализуется в lowercase, role всегда user, вместе с учётной записью создаётся пустой виртуальный wallet. Администратор создаётся только оператором через uv run --locked python scripts/seed_demo_admin.py; публичного admin registration нет. Роль и active flag перечитываются из БД на каждом защищённом запросе. PATCH profile требует optimistic version. Admin disable требует version, не позволяет отключить самого себя и пишет audit_log в той же транзакции.

C2 реализован в API v1: PATCH /api/v1/users/me принимает profile_storage_consent и синтетический профиль; consent=true создаёт/обновляет demo_profiles, consent=false удаляет профиль. Аудит содержит только факт изменения согласия, не I/E/O. POST /api/v1/underwriting/applications также сохраняет переданный профиль только при profile_storage_consent=true.

## 4. Синтетический профиль — APPROVED C2

- При opt-in пользователь может сохранить только синтетические I/E/O значения в demo_profiles.
- Без opt-in клиент передаёт значения только в текущем расчётном запросе; backend не сохраняет их и не помещает в logs/agent_calls/audit.
- Реальные финансовые анкеты и личные данные запрещены.
- DTO не возвращает financial profile без необходимости; GET profile требует того же владельца.
- Исходные значения I/E/O не передаются в LLM.

## 5. Кошелёк

| Метод/путь | Роль | Назначение |
|---|---|---|
| GET /api/v1/wallets/me | user | balance и version |
| GET /api/v1/wallets/me/transactions | user | свой ledger; фильтр kind, сортировка created_at desc |
| POST /api/v1/wallets/me/topup | user | учебное пополнение с ограничением суммы и idempotency_key |

Реализовано в v1. Пополнение — виртуальное демо-действие, не платёжная интеграция. Ledger insert и обновление баланса — одна транзакция, Idempotency-Key не допускает дублей. WALLET_MAX_TOPUP_MINOR задаёт верхний предел (по умолчанию 10 000 000 копеек = 100 000.00 RUB).

## 6. Каталог

| Метод/путь | Роль | Назначение |
|---|---|---|
| GET /api/v1/products | user | каталог с фильтрами category, price_min/max, q |
| GET /api/v1/products/{product_id} | user | карточка товара |
| POST /api/v1/admin/products | admin | создать вымышленный товар |
| PATCH /api/v1/admin/products/{product_id} | admin | изменить поля или архивировать через is_active |

Реализовано в v1. Цена товара в заявке фиксируется snapshot-значением; изменение товара не переписывает уже созданные заявки/заказы. Риск-параметры доступны администратору только через GET /api/v1/admin/risk-rules, запись через API отсутствует.

## 7. Лимит, заявка и решение

| Метод/путь | Роль | Назначение |
|---|---|---|
| GET /api/v1/underwriting/me/limit | user | LimitQuote, расчёт на лету |
| POST /api/v1/underwriting/applications | user | создать заявку и синхронное решение |
| GET /api/v1/underwriting/applications | user | свои заявки и решения |
| GET /api/v1/underwriting/applications/{application_id} | user/admin | заявка; чужой объект скрыт как 404 |

Пример запроса:

{
  "product_id": "uuid",
  "profile": {
    "income": "90000.00",
    "monthly_expenses": "35000.00",
    "existing_obligations": "10000.00"
  },
  "profile_storage_consent": false
}

Если согласие на сохранение ранее получено, профиль может быть загружен из demo_profiles; в противном случае поля profile используются только для текущего запроса. Для активного хранения нужен явный opt-in.

Реализовано в v1. Внешние money values — строки с двумя знаками, внутри используется integer kopecks. Новый calculate_limit_minor следует формуле в minor units; legacy calculate_limit и /api/assess сохранены без изменений. Ответ включает application, decision, reasons, explanation и при одобрении order/plan/installments. При отказе заявка сохраняется, но заказ и план не создаются.

Реализовано в v1. По утверждённому C5: active overdue возвращает rejected + reason OVERDUE_ACTIVE, без создания заказа и графика. Статус overdue читается только из доверенной БД и повторно проверяется внутри транзакции создания заявки. Дата в прошлом сама по себе не меняет статус. Это не меняет числовую формулу лимита.

## 8. Заказы, план и платежи

| Метод/путь | Роль | Назначение |
|---|---|---|
| GET /api/v1/orders | user | свои заказы |
| GET /api/v1/orders/{order_id} | user/admin | свой заказ и план |
| GET /api/v1/payment-plans | user | свои графики |
| GET /api/v1/payment-plans/{plan_id} | user/admin | график и четыре платежа |
| GET /api/v1/installments | user | свои платежи, фильтр status/due_date |
| POST /api/v1/installments/{installment_id}/pay | user | ручное учебное погашение |
| GET /api/v1/payments | user | факты погашений |

Ручная оплата:
- сумма и статус берутся из БД, не принимаются от клиента;
- user может погасить только свой платёж;
- повторный запрос не создаёт вторую оплату;
- недостаточный баланс — 409 без частичных записей;
- транзакция изменяет wallet, ledger, payment и installment атомарно.

Реализовано в v1: GET /api/v1/orders, GET /api/v1/payment-plans, GET /api/v1/installments, POST /api/v1/installments/{id}/pay и GET /api/v1/payments. Погашение берёт сумму и статус из БД, сверяет владельца и Idempotency-Key; wallet, ledger, payment и installment меняются атомарно. Автосписание, пени и виртуальные часы не реализованы.

### Сводка и Telegram

- GET /api/v1/users/me/summary возвращает показатели всех неотменённых заказов пользователя, независимо от страницы графика.
- В конфигурации с токеном доступны POST /api/v1/users/me/telegram для привязки и DELETE по тому же адресу для отвязки. POST /api/v1/auth/telegram принимает подписанные данные запуска. См. [порядок проверки](../TELEGRAM.md).
- При равном времени вторичный порядок журнала определяется по tx_id по убыванию. Пагинация не фиксирует снимок. После пополнения запрашивается первая страница.

## 9. Напоминания

| Метод/путь | Роль | Назначение |
|---|---|---|
| GET /api/v1/reminders | user | собственные уведомления и их статусы |
| GET /api/v1/reminders/{reminder_id} | user | одно уведомление |

Реализовано чтение собственных reminder-записей через GET /api/v1/reminders и GET /api/v1/reminders/{id}; owner scope проверяется на сервере. Reminder Agent определяет статусы по доверенным данным Backend; клиент не может подделать due_date, сумму или статус. Кабинет показывает ожидающие уведомления. В совместном режиме /notify включает проверку раз в минуту. Доставка использует inapp-запись и не меняет её статус на sent. Подписка сбрасывается при перезапуске.

## 10. Административный контур

Все маршруты требуют admin. Изменения пишутся в audit_log.

| Метод/путь | Назначение |
|---|---|
| GET /api/v1/admin/risk-rules | разрешённые параметры и их версии — read-only, реализовано в v1 |

| POST /api/v1/admin/validation-runs | независимый прогон 50 сценариев |
| GET /api/v1/admin/validation-runs | история прогонов |
| GET /api/v1/admin/validation-runs/{run_id} | детали тестовых случаев |
| GET /api/v1/admin/reports/overview | агрегированные метрики |
| GET /api/v1/admin/audit | события аудита |

Риск-конфигурация доступна администраторам только для чтения. Изменение параметров через API/UI запрещено; изменения выполняются code PR с тестами и обновлением ruleset_version.

Управление виртуальным временем, автосписанием, пеней и экспорт CSV из исходного комплекта не входит в текущий API до отдельного решения.

## 11. Состояние совместимости и OpenAPI

- Текущие пять endpoints сохраняются как действующая версия прототипа.
- Новые endpoints добавляются постепенно, через отдельные роутеры и response_model.
- Не выставлять заголовок Sunset и не удалять legacy маршруты, пока v1 не покрывает функциональность, UI переключён, тесты проходят и Product Owner отдельно не одобрил удаление.
- После принятия контракта сохранить OpenAPI snapshot в docs/api/openapi.json и добавить CI-тест расхождения схемы.
- Обратная несовместимость в рамках MVP запрещена без отдельного миграционного плана.
