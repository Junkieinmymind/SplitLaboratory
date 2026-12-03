# Целевая схема данных и правила расчётов

> Статус: TARGET / RFC. Это проект схемы, не миграция и не описание текущей БД. Согласование — Issue #13.

## 1. Общие соглашения

- БД: SQLite. Tortoise ORM — единственный ORM.
- PK: UUID, хранить в SQLite как TEXT. Внешние ключи называются по сущности.
- Денежные значения внутри БД и Python: целые копейки (minor units), например 10 100,00 ₽ = 1 010 000. Float запрещён.
- Граница API: деньги сериализуются строкой с двумя знаками после точки, например "10100.00". Преобразование выполняется в одном общем money utility.
- Даты: бизнес-дата платежа — DATE; момент события — UTC datetime; API — RFC 3339 с Z.
- Отсутствие значения — NULL, не подменять нулём.
- Не удалять физически заказы, решения, платежи, проводки, аудит и историю вызовов. Использовать статусы/архивацию.
- M-таблицы (изменяемые): created_at, updated_at, version. Изменяющий запрос сверяет version; конфликт — 409.
- Журналы append-only: wallet_transactions, payments, underwriting_decisions, agent_calls, audit_log, validation_runs и items.
- SQLite WAL, foreign_keys=ON и busy_timeout должны настраиваться для каждого соединения. WAL не превращает SQLite в multi-writer DB: запись сериализуется; транзакции должны быть короткими.
- Сетевые вызовы LLM/Telegram никогда не выполняются внутри транзакции БД.

## 2. Пользователи и synthetic profile

### users — учётная запись (C1 CONDITIONAL)

| Поле | Тип | Правило |
|---|---|---|
| user_id | UUID/TEXT | PK |
| username | TEXT | UNIQUE, без необходимости собирать реальный email |
| password_hash | TEXT | Argon2; исходный пароль не хранится |
| role | TEXT | CHECK user/admin; публичная регистрация создаёт только user |
| display_name | TEXT NULL | только псевдоним/демо-имя |
| is_active | BOOL | default true; отключение вместо удаления |
| created_at, updated_at, version | UTC / integer | optimistic concurrency |

Admin создаётся только безопасным seed/операторским процессом. Никаких default password в репозитории. JWT secret находится в secret store/environment; публичный запуск с дефолтным ключом запрещён.

### demo_profiles — синтетическая финансовая анкета (C2 CONDITIONAL)

| Поле | Тип | Правило |
|---|---|---|
| profile_id | UUID/TEXT | PK |
| user_id | UUID/TEXT | FK users, UNIQUE |
| monthly_income_minor | BIGINT | NOT NULL, >= 0 |
| monthly_expenses_minor | BIGINT | NOT NULL, >= 0 |
| monthly_obligations_minor | BIGINT | NOT NULL, >= 0 |
| consent_granted_at | UTC datetime | обязательно для постоянного хранения |
| created_at, updated_at, version | — | стандартные |

Правила:
- Сохраняются только явно синтетические учебные значения, не реальные анкеты.
- Постоянное хранение включается только после отдельного явного opt-in. Без opt-in расчёт принимает I/E/O в текущем запросе, не сохраняет их и не возвращает их в последующих DTO.
- Не передавать эти поля в LLM, prompts, agent_calls, логи, audit_log, тесты реальных пользователей или Git.
- В MVP не собирать реальные ФИО, адреса, телефоны, email и банковские реквизиты. Для входа достаточно локального username.
- Отключение opt-in требует очистки demo_profiles по согласованному безопасному процессу; append-only финансовые журналы не должны включать эти поля.

До согласования C1/C2 текущая SECURITY.md остаётся действующей: постоянное хранение анкетных значений не включено.

## 3. Справочники

### products

| Поле | Тип | Правило |
|---|---|---|
| product_id | UUID/TEXT | PK |
| name | TEXT | NOT NULL |
| description | TEXT NULL | описание вымышленного товара |
| category | TEXT | allowlist из API spec |
| price_minor | BIGINT | > 0 |
| is_active | BOOL | default true |
| created_at, updated_at, version | — | стандартные |

Цена копируется в заявку как snapshot. Изменение товара не меняет историческую заявку или график.

### risk_rule_config — конфигурация параметров риска (C6 CONDITIONAL)

| Поле | Тип | Правило |
|---|---|---|
| rule_key | TEXT | PK, только allowlist |
| value | TEXT | сериализованное typed value |
| value_type | TEXT | int / decimal / bool |
| updated_at | UTC datetime | |
| version | integer | optimistic concurrency |
| updated_by | UUID/TEXT NULL | FK users, только admin |

Допустимые ключи и их min/max задаются в коде и тестах, а не редактируются администратором: например income_share, cap_limit_minor, min_limit_minor, round_to_minor и коэффициенты истории. Структура формулы не меняется через API. Изменение требует роли admin, version и audit event.

Каждое решение сохраняет ruleset_version и snapshot фактически применённых параметров, чтобы позднее изменение настроек не меняло смысл старого решения.

## 4. Заявки и решения

### underwriting_applications

| Поле | Тип | Правило |
|---|---|---|
| application_id | UUID/TEXT | PK |
| user_id | UUID/TEXT | FK users |
| product_id | UUID/TEXT | FK products |
| price_minor | BIGINT | snapshot цены, > 0 |
| status | TEXT | approved / rejected |
| created_at, updated_at, version | — | стандартные |

### underwriting_decisions — неизменяемый факт

| Поле | Тип | Правило |
|---|---|---|
| decision_id | UUID/TEXT | PK |
| application_id | UUID/TEXT | FK application, UNIQUE |
| user_id | UUID/TEXT | FK users |
| decision | TEXT | approved / rejected |
| limit_minor | BIGINT | >= 0 |
| price_minor | BIGINT | > 0 |
| history_kind | TEXT | none / on_time / late |
| reasons | JSON | [{code, params}], единый reason catalog |
| explanation | TEXT | одно предложение |
| explanation_source | TEXT | template / llm |
| engine_version | TEXT | версия кода/правил |
| ruleset_version | INTEGER | версия risk config |
| risk_config_snapshot | JSON | только применённые безопасные константы |
| created_at | UTC datetime | append-only |

Ни один LLM-ответ не может изменить decision, limit, reasons или risk_config_snapshot.

## 5. Покупки, планы и платежи

### orders

| Поле | Тип | Правило |
|---|---|---|
| order_id | UUID/TEXT | PK |
| application_id | UUID/TEXT | FK applications, UNIQUE |
| user_id / product_id | UUID/TEXT | FK |
| total_minor | BIGINT | > 0, snapshot цены |
| status | TEXT | active / completed / cancelled |
| created_at, updated_at, version | — | стандартные |

Одобренная заявка создаёт order; отказ order не создаёт.

### payment_plans

| Поле | Тип | Правило |
|---|---|---|
| plan_id | UUID/TEXT | PK |
| order_id | UUID/TEXT | FK orders, UNIQUE |
| user_id | UUID/TEXT | FK users |
| payments_count | INTEGER | ровно 4 для текущего кейса |
| interval_days | INTEGER | 7 для текущего кейса |
| first_due_date | DATE | дата первого платежа |
| status | TEXT | active / completed |
| created_at, updated_at, version | — | стандартные |

Параметры 2–3 платежа, интервалы 14/30 дней не включать без отдельного согласования: исходный сценарий проекта — четыре еженедельные части.

### installments

| Поле | Тип | Правило |
|---|---|---|
| installment_id | UUID/TEXT | PK |
| plan_id | UUID/TEXT | FK payment_plans |
| sequence_no | INTEGER | 1..4; UNIQUE(plan_id, sequence_no) |
| amount_minor | BIGINT | > 0 |
| due_date | DATE | виртуальная/плановая дата; см. статус time engine |
| status | TEXT | pending / paid / overdue / paid_late |
| paid_at | UTC datetime NULL | фактическое виртуальное время, если соответствующий механизм будет принят |
| late_fee_minor | BIGINT | default 0; ненулевое значение заблокировано до отдельного решения о пене |
| created_at, updated_at, version | — | стандартные |

Статус overdue должен устанавливаться только доверенным backend-процессом/симуляцией по утверждённому источнику времени. Не вычислять его независимо в UI, Telegram или LLM.

### payments — факт погашения

| Поле | Тип | Правило |
|---|---|---|
| payment_id | UUID/TEXT | PK |
| installment_id | UUID/TEXT | FK installments, UNIQUE для одного полного погашения |
| principal_minor | BIGINT | > 0 |
| fee_minor | BIGINT | default 0; пеня пока не утверждена |
| source | TEXT | manual / simulated |
| idempotency_key | TEXT | UNIQUE |
| paid_at | UTC datetime | время операции |
| created_at | UTC datetime | append-only |

Одна запись payment описывает факт погашения principal и при наличии отдельно согласованной комиссии/пени fee. Связь с ledger идёт через related_type/related_id, а не одним wallet_tx_id: у одного платежа может быть основная проводка и отдельная fee-проводка.

### wallets

| Поле | Тип | Правило |
|---|---|---|
| wallet_id | UUID/TEXT | PK |
| user_id | UUID/TEXT | FK users, UNIQUE |
| balance_minor | BIGINT | NOT NULL, CHECK >= 0 |
| created_at, updated_at, version | — | стандартные |

### wallet_transactions — неизменяемый ledger

| Поле | Тип | Правило |
|---|---|---|
| tx_id | UUID/TEXT | PK |
| wallet_id | UUID/TEXT | FK wallets |
| kind | TEXT | seed_grant / topup / payment / late_fee / refund |
| amount_minor | BIGINT | signed integer; credit > 0, debit < 0 |
| related_type | TEXT NULL | payment / installment / topup / seed |
| related_id | UUID/TEXT NULL | связанная сущность |
| idempotency_key | TEXT | UNIQUE |
| comment | TEXT NULL | без PII и анкет |
| created_at | UTC datetime | append-only |

Инварианты:
- изменение balance_minor и добавление соответствующей проводки — одна БД-транзакция;
- повтор одного idempotency_key не создаёт вторую операцию;
- balance_minor равен сумме всех wallet_transactions.amount_minor данного кошелька;
- недостаточный баланс — отказ без частичного изменения;
- wallet_transactions не обновляется и не удаляется.

## 6. Напоминания и AI-метаданные

### reminders

| Поле | Тип | Правило |
|---|---|---|
| reminder_id | UUID/TEXT | PK |
| user_id / installment_id | UUID/TEXT | FK |
| kind | TEXT | upcoming / overdue |
| channel | TEXT | inapp / telegram |
| scheduled_for | UTC datetime | |
| sent_at | UTC datetime NULL | |
| status | TEXT | pending / sent / failed / cancelled |
| message_text | TEXT | финальный текст только из безопасных фактов |
| template_id | TEXT NULL | |
| created_at, updated_at, version | — | |

Уникальность — UNIQUE(installment_id, kind, channel). Это позволяет иметь in-app и Telegram доставку одного события без случайного конфликта уникальности. Повторный запуск не создаёт дублей в одном канале. Тексты и данные не передаются в логи.

### agent_calls — только метаданные

| Поле | Тип | Правило |
|---|---|---|
| call_id | UUID/TEXT | PK |
| agent | TEXT | explainer / reminder |
| entity_type / entity_id | TEXT | decision / reminder |
| template_id | TEXT | версия шаблона |
| model | TEXT NULL | null при fallback без вызова |
| status | TEXT | ok / fallback / error |
| latency_ms | INTEGER NULL | |
| created_at | UTC datetime | append-only |

Запрещено хранить prompts, LLM responses, анкеты, пароли, access tokens или сообщения, содержащие личные данные.

## 7. Администрирование и качество

### audit_log — владелец Backend, проверка QA

| Поле | Тип | Правило |
|---|---|---|
| audit_id | UUID/TEXT | PK |
| actor_user_id | UUID/TEXT NULL | FK users; NULL только системные события |
| action | TEXT | например risk_rule.update, user.disable |
| entity_type / entity_id | TEXT | изменённая сущность |
| details | JSON NULL | только безопасные old/new значения |
| created_at | UTC datetime | append-only |

Аудит записывается в той же транзакции, что и соответствующее admin-изменение. QA проверяет наличие и корректность аудита, но не владеет бизнес-записью.

### validation_runs

| Поле | Тип | Правило |
|---|---|---|
| run_id | UUID/TEXT | PK |
| total_cases | INTEGER | ожидается 50 |
| correct_cases | INTEGER | 0..total_cases |
| accuracy | Decimal/text | correct_cases / total_cases |
| engine_version | TEXT | |
| ruleset_version | INTEGER NULL | |
| started_at / finished_at | UTC datetime | append-only |

### validation_run_items

| Поле | Тип | Правило |
|---|---|---|
| item_id | UUID/TEXT | PK |
| run_id | UUID/TEXT | FK validation_runs |
| case_no | INTEGER | 1..50; UNIQUE(run_id, case_no) |
| expected_decision / actual_decision | TEXT | |
| expected_limit_minor / actual_limit_minor | BIGINT | |
| is_correct | BOOL | совпадают и decision, и limit |
| created_at | UTC datetime | append-only |

Ожидаемые метки задаются независимо от функции calculate_limit. Генератор эталонной разметки не может вызывать тестируемый Risk Engine.

## 8. Отложенная модель виртуального времени

Исходный комплект предлагает таблицу time_state, автосписание и единый виртуальный clock. Это хорошая демонстрационная функция, но она зависит от решения Product Owner о фоновой обработке и сценарии оплаты. Поэтому time_state не входит в текущую обязательную схему до отдельного согласования.

Если решение будет принято, единственный источник бизнес-времени — time_state.virtual_now; ticker обрабатывает полуоткрытый интервал [prev, now) ровно один раз, с сохранённым last_tick_at и idempotency keys. datetime.now() не может быть скрытой альтернативой в доменной логике.

## 9. Формулы и бизнес-инварианты

### 9.1 Демо-лимит — сохраняется текущая формула

I, E, O выражены в minor units; k — коэффициент истории.

- D = max(I - E - O, 0)
- L0 = min(0.30 × D, 3 000 000 minor units)
- L = floor((L0 × k) / 10 000) × 10 000 minor units
- k: 1.00 — подтверждённая положительная история; 0.75 — нет истории; 0.40 — просрочки в истории.
- Минимальный лимит: 100 000 minor units.
- Запрошенная сумма не может превышать L.

Это учебная эвристика, не банковская политика. Текущий код хранит расчёты в целых рублях; перевод Risk Engine и API на minor units — координированная миграция, не одиночное изменение.

### 9.2 Блокировка активной просрочки — C5 CONDITIONAL

Если у пользователя есть хотя бы один installment со статусом overdue, новая заявка отклоняется с OVERDUE_ACTIVE и не создаёт заказ/план. Это отдельное eligibility-правило, не изменение формулы L. Источник статуса overdue должен быть согласован и протестирован.

### 9.3 График четырёх платежей

Для суммы T в копейках:
- base = floor(T / 4)
- installments 1–3 = base
- installment 4 = T - 3 × base
- сумма всех четырёх частей строго равна T.

Пример: 9 995,01 ₽ = 999 501 minor; base = floor(T / 4) = 249 875 minor = 2 498,75 ₽; первые три платежа равны base, последний = 249 876 minor = 2 498,76 ₽. Сумма частей ровно 9 995,01 ₽. Округлять и отображать только после вычисления в minor units.

### 9.4 Баланс и ledger

- Начальное значение balance_minor = сумма seed/topup/payment/refund ledger transactions.
- Любой debit выполняется только когда balance_minor достаточно.
- Ledger insert и balance update — атомарны.
- Идемпотентный повтор возвращает исходный результат операции или conflict, но никогда не создаёт дубль.
- Сумма principal и fee в payment должна совпадать с суммой соответствующих debit проводок, если fee-политика будет принята.

### 9.5 Пеня

Пеня 10% из исходного комплекта не утверждена пользователем как обязательное решение. Сейчас late_fee_minor остаётся нулём. Не начислять штрафы и не менять баланс из-за просрочки без отдельного RFC и решения PO.

## 10. Миграции и безопасный переход

- Текущее состояние использует одну таблицу demo_events через Tortoise ORM; не удалять её и не пересоздавать с потерей данных.
- Цель — версионируемые миграции одной линейной цепочкой. Aerich — кандидат из исходного комплекта, но пока не установлен.
- Добавление Aerich требует проверки совместимости с текущей версией Tortoise ORM, обновления pyproject.toml и uv.lock одной согласованной операцией, чистой миграции и теста сохранения старого demo_events.
- generate_schemas=True нельзя просто удалить, пока миграционный путь не воспроизведён на копии БД и не проверено сохранение данных.
- Применённые миграции не переписывать. Сброс БД, удаление Docker volume и destructive migration запрещены без отдельного разрешения владельца данных.
