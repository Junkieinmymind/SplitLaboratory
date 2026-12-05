# План SL-06 — QA / DevOps: сквозные тесты и Docker smoke

- Человек-владелец: @kraxmal123097
- AI-профиль: `.github/agents/qa-devops-engineer.agent.md`
- GitHub Issue: [#6](https://github.com/Junkieinmymind/SplitLaboratory/issues/6)
- Статус плана: legacy API smoke, Docker HEALTHCHECK, wheel packaging и сохранение SQLite volume после рестарта реализованы в PR #16/#18; финальный CI прошёл. Целевые v1 E2E для auth/wallet/order/installments/overdue/reminder ожидают runtime-модулей Backend/AI.

## Цель

Подготовить независимую проверку полного BNPL-демо: каталог → оценка лимита → учебная покупка → четыре платежа → просрочка → Reminder Agent → история → Docker health.

## Выполнено в PR #16/#18

- Black-box smoke: health, пять товаров, assessment, четыре симулированных платежа, метрики.
- Docker HEALTHCHECK и проверка healthy состояния контейнера.
- Повторный запуск контейнера с тем же SQLite volume и проверка сохранённых event metrics.
- Wheel build и проверка наличия `splitlab/data/products.json` в дистрибутиве.
- E2E pytest для legacy API, четырёх частей и сохранения метрик после перезапуска TestClient.

## Осталось заблокированным до реализации целевого backend

1. Матрица тестовых сценариев и ожидаемых результатов.
2. Разделение unit, API, integration и E2E тестов.
3. Контрактные проверки для новых API по утверждённому `docs/mvp-spec/API.md`; запускать интеграционные проверки после появления runtime endpoints.
4. Docker smoke: чистая сборка, запуск и `GET /api/health` с проверкой реальной доступности БД; проверить сохранение volume после рестарта.
5. Проверка wheel packaging и наличия `splitlab/data/products.json` в дистрибутиве; список оставшихся рисков CI.

## Ограничения

- Владелец может создать отдельную ветку и Pull Request; реальные credentials и сетевые отправки в тестах не используются.
- Не тестировать отсутствующие endpoints как реализованные; их acceptance-сценарии держать как ожидающие до появления кода. Утверждённый target contract использовать как источник ожидаемой формы.
- Не использовать живые GigaChat/Telegram credentials.
- Все данные синтетические; сетевые отправки в тестах запрещены.
