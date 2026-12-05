# План SL-06 — QA / DevOps: сквозные тесты и Docker smoke

- Человек-владелец: @kraxmal123097
- AI-профиль: `.github/agents/qa-devops-engineer.agent.md`
- GitHub Issue: [#6](https://github.com/Junkieinmymind/SplitLaboratory/issues/6)
- Статус плана: PR #16 открыт из `feature/SL-e2e-qa-docker` в `feature/agent-shared-memory`; CI passed, v1 сценарии заблокированы отсутствующими модулями.
- GitHub PR: https://github.com/Junkieinmymind/SplitLaboratory/pull/16
- Блокирующие сценарии в Issue: https://github.com/Junkieinmymind/SplitLaboratory/issues/6#issuecomment-7421587123

## Цель

Подготовить независимую проверку полного BNPL-демо: каталог → оценка лимита → учебная покупка → четыре платежа → просрочка → Reminder Agent → история → Docker health.

## Матрица сквозных сценариев и тестовый план

Все данные сценариев синтетические. API v1 ниже — утверждённая цель из `docs/mvp-spec/API.md`, не описание работающего runtime.

| Сценарий | Фактический endpoint / целевой endpoint | Ключевые проверки | Статус |
|---|---|---|---|
| Каталог | `GET /api/products` | HTTP 200, пять вымышленных товаров; каталог доступен в исходном запуске и wheel | Реализован; покрывается API и Docker smoke |
| Оценка лимита | `POST /api/assess`; цель: `GET /api/v1/underwriting/me/limit` и `POST /api/v1/underwriting/applications` | детерминированное решение, одобрение суммы товара, объяснение; без сохранения финансовых полей | Legacy endpoint реализован; v1 заблокирован |
| Учебная покупка | Цель: application → order/payment plan | одобренная заявка создаёт order и план; отказ не создаёт их | Заблокирован: application/order отсутствуют; `/api/simulate` покупку не создаёт |
| Четыре платежа | `POST /api/simulate`; цель: `GET /api/v1/payment-plans/{id}` | ровно четыре еженедельные части; сумма частей равна цене, остаток распределён; сетевых/реальных платежей нет | Legacy симуляция реализована, план не сохраняется; v1 заблокирован |
| Просрочка | `POST /api/simulate`; цель: installment status + underwriting C5 | legacy показывает гипотетическую задержку; v1 проверяет unpaid overdue → `OVERDUE_ACTIVE`, без order/plan | Симуляция задержки реализована; реальная просрочка и C5 заблокированы |
| Reminder Agent | Цель: `GET /api/v1/reminders` | напоминание основано на due date/status, клиент не может подменить сумму/срок; Telegram не отправляется | Заблокирован: Agent и endpoint отсутствуют |
| История | `GET /api/metrics`; цели: `/api/v1/orders`, `/api/v1/installments`, `/api/v1/payments`, wallet transactions | legacy агрегаты сохраняются после перезапуска; v1 история пользователя изолирована и сортируется/фильтруется по контракту | Метрики реализованы; пользовательская история/ledger заблокированы |
| Docker health | `GET /api/health` + Docker `HEALTHCHECK` | health читает SQLite; чистый контейнер healthy; API flow проходит; агрегатные события остаются после restart с тем же volume | GitHub Actions passed; Docker CLI локально отсутствует |

### Слои и порядок тестирования

1. Unit: существующие risk/simulator проверки, включая сумму четырёх частей и границы задержки.
2. API/integration: `TestClient` проходит по реальным маршрутам приложения и временной SQLite; smoke flow связывает каталог, assessment, schedule и метрики, затем открывает приложение повторно.
3. Black-box Docker: чистый image, встроенный healthcheck, HTTP smoke против опубликованного порта, остановка/повторный запуск с тем же volume и проверка сохранённых метрик.
4. Package: сборка wheel и проверка наличия `splitlab/data/products.json`.
5. Будущий v1 E2E: auth/ownership → каталог → underwriting/application → order/four installments → overdue/C5 → reminder → owner-scoped history. Не включать в успешный набор до реализации endpoint и backend-моделей.

Для всех слоёв используются только синтетические данные, локальная SQLite и шаблонные объяснения; внешние сети, GigaChat и Telegram не вызываются.

### Блокирующие v1 сценарии для Issue #6

- **Покупка и график:** после login выбрать активный продукт и создать заявку; проверить application/decision, snapshot цены, создание order и ровно четырёх installments только при одобрении. При отказе order/plan отсутствуют.
- **Погашение:** оплатить installment владельца; сумма берётся из БД. Недостаточный виртуальный баланс возвращает `409 INSUFFICIENT_FUNDS` без частичных изменений; повторный запрос не создаёт вторую оплату; конкурентная версия проверяет `409 VERSION_CONFLICT`.
- **Просрочка / C5:** создать overdue unpaid installment через согласованный тестовый механизм; новая заявка сохраняется как rejected с `OVERDUE_ACTIVE`, а order и план не создаются. Погашенный или будущий installment не блокирует заявку.
- **Reminder Agent:** due-soon и overdue напоминания соответствуют persisted due date/status; смена даты/суммы клиентом невозможна; GET доступен только владельцу. Тестовый канал не отправляет Telegram.
- **История и изоляция:** orders, installments, payments и ledger принадлежат только авторизованному владельцу; чужие ID дают 404; фильтры применяются до пагинации, пустой список — 200 с `items=[]`.
- **Auth prerequisite:** guest не читает wallet, order, reminders или историю; user не получает admin-функции; пароль не возвращается. Эти проверки блокируются до C1 auth и целевых моделей.

## Выполнение и доказательства

- `uv lock --check` — passed.
- `uv run --locked --extra dev ruff check src tests scripts` — passed.
- `uv run --locked --extra dev pytest` — passed: 21 tests; one upstream Starlette/httpx deprecation warning.
- `uv build --wheel` + wheel archive assertion for `splitlab/data/products.json` — passed.
- `python scripts/docker_smoke.py` against local Uvicorn — passed; app restart against the same temporary SQLite file also passed. This is HTTP smoke, not a Docker run.
- GitHub Actions `test` on PR #16 head `d7cff94` — passed, including Docker build, healthcheck, API smoke, volume restart and wheel asset check ([workflow run](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/47406698118)).
- Docker build/container smoke was not run locally because Docker CLI is unavailable; the CI run above provides the container verification.
- Целевые v1 сценарии остаются заблокированными до появления кода; фиктивные роуты и тестовые подмены успешного ответа не добавлять.

## Первый результат от агента

1. Матрица тестовых сценариев и ожидаемых результатов — выше.
2. Разделение unit, API, integration, Docker black-box и package проверок — выше.
3. Контрактные E2E проверки для новых API — блокирующие сценарии перечислены выше.
4. Docker smoke: чистая сборка, DB-aware `GET /api/health` и сохранность volume после рестарта.
5. Wheel assets: catalog inclusion is verified by CI.

## Ограничения

- Владелец может создать отдельную ветку и Pull Request; реальные credentials и сетевые отправки в тестах не используются.
- Не тестировать отсутствующие endpoints как реализованные; их acceptance-сценарии держать как ожидающие до появления кода. Утверждённый target contract использовать как источник ожидаемой формы.
- Не использовать живые GigaChat/Telegram credentials.
- Все данные синтетические; сетевые отправки в тестах запрещены.
