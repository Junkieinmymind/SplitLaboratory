# SplitLab — отчёт о проверках к защите

**19 декабря 2026 года.** Проверен [код релиза d2bde30](https://github.com/Junkieinmymind/SplitLaboratory/tree/d2bde304e0212ea7772d1b053ab3a03554872bb9). [PR #86](https://github.com/Junkieinmymind/SplitLaboratory/pull/86) прошёл [GitHub Actions](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/50405187361). Содержимое файлов после слияния совпало с проверенной веткой.

## Что проверено

| Проверка | Результат | Граница вывода |
|---|---|---|
| Linux и Windows | Оба задания CI успешны. В полном окружении 278 тестов и 8 вложенных проверок. В базовом 247 прошли, 31 пропущен. Для Telegram отдельно прошли 42 | Наборы пересекаются, складывать их нельзя |
| Расчёт лимита | 50/50 основных заявок, из них 17 одобрений и 33 отказа. Ещё 9/9 граничных. Причины совпали в 59/59 | Проверено соответствие учебным правилам. Прогноз реальных неплатежей не оценивался |
| Chrome и локальный API | Две вкладки, профиль и конфликт правок, личный товар, перенос сроков, удаление до оплаты, архив и повторный вход. После пополнения на 8 000 ₽ и первого взноса обе вкладки показали 6 000 ₽ и две операции | [Браузерный сценарий](../scripts/browser_smoke.py) использует режим Mini App в Chrome |
| Сбой связи | 30 сигналов восстановления вызвали 10 чтений без записей в тестовой конфигурации. Старый ответ и ошибка 503 не сняли предупреждение. Успешный повтор его убрал | [Проверка восстановления сеанса](../scripts/profile_smoke.py) использует имитацию ответов |
| Параллельная нагрузка | 16 исполнителей, 3 аккаунта, 48 записей и 384 чтения. 95% чтений уложились в 43,2 мс, максимум 69,7 мс. Дополнительно 16 повторов с одним ключом при 80 чтениях дали одно зачисление | [Замер в CI](../scripts/sync_stress.py). Производительность Railway под нагрузкой не оценивалась |
| Сохранность | Docker сохранил кошелёк, заказ, взносы, оплату и журнал при пересоздании с тем же томом. [Тест привязки](../tests/test_telegram_access.py) сверил данные после повторного открытия SQLite | Подпись Telegram в тесте синтетическая |
| Ручная проверка | Команда сообщила о проведении проверки приложения | Протокол с результатами отдельных шагов не передан. Число участников и дни пилота из этого сообщения не выводятся |

## Регрессии релиза

- [Архив и история](../tests/test_user_controls.py). После двух платежей, смены шага с 7 на 14 дней и закрытия заказа архив показывал 7. Теперь детали и списки возвращают 14. Для трёх заказов число SELECT в локальном тесте снизилось с 15 до 9, как и для одного заказа.
- При временной ошибке проверки входа можно повторить её. Истёкший токен удаляется, данные свежего запуска Telegram остаются доступны для входа. Обновление сохраняет черновик интервала и раскрытый архив.

## Опубликованный сервис

При проверке Railway обслуживал `d2bde30`. HTML, CSS и JS совпали с файлами релиза. Обычная страница и `/?source=telegram` вернули одинаковый HTML. Отпечаток `X-SplitLab-UI` равен `6e08b206641c`, политика кеширования — `no-store`. Проверка `/api/health` вернула 200, кошелёк без входа — ожидаемый 401.

В журнале зафиксирован `Telegram getUpdates ready`. Это подтверждает связь бота с Telegram. Доставку конкретному подписчику проверяют отдельно. Один синтетический запрос к `/api/assess` на 8 000 ₽ вернул одобрение, лимит 10 100 ₽ и `explanation_mode=gigachat`. Для заявки Mini App смотри `explanation_source` в ответе API v1. Доля ответов модели по одному запросу неизвестна.

[Повторить проверки](ROADMAP.md#проверки-релиза) · [Сценарий показа](DEMO_SCRIPT.md) · [Метрики пилота](PILOT_METRICS.md)

---

## Архив отчёта от 13 декабря 2026 года

Далее сохранены результаты только для #29. Ограничения того прогона относятся к версии на 13 декабря.

**Merged in PR #29:** e572a05950a7de352b71d8276d105b0cc714adbb.

> Historical report for #29. Browser coverage was added in #42. See the [current project board](PROJECT_BOARD.md) and [test commands](ROADMAP.md).

### Runtime/API coverage

- Auth: register/login, guest 401, bearer-protected user endpoints.
- Catalog and underwriting: list products, get limit quote, submit application, check approved decision and server-generated four-installment plan.
- Wallet/ledger: zero initial balance, top-up, idempotent repeated top-up, payment of a persisted installment, resulting balance and transaction ledger.
- Orders/history: owner can list/open own order; foreign owner gets 404.
- C5: backend-set overdue status rejects a new application with OVERDUE_ACTIVE; there is no public client endpoint to self-mark an installment overdue.
- C2: transient profile with consent false is not persisted.
- Reminders: owner-scoped read endpoint returns an empty list for the synthetic flow; no generation/sending is claimed.

### Persistence after process restart

A TestClient test opens the same SQLite file in a second FastAPI lifespan and confirms persisted wallet balance, order, four installments, payment record and ledger. It retries the original top-up/payment idempotency keys and confirms no duplicate debit/credit.

The Docker smoke does the same against a running container: it executes a real HTTP BNPL path, stops/removes the container, starts a new container with the same named SQLite volume, logs in again and verifies the wallet, order, installments, payments and ledger. The workflow supplies only a fixed test JWT secret, not production credentials.

### Final CI evidence

- Push run: [49134495956](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/49134495956) — success.
- Pull-request run: [49134700367](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/49134700367) — success.
- Results: **81 pytest passed, 1 warning**; Ruff, Node syntax, uv lock/install, wheel and packaged catalogue, Docker build/health/HTTP smoke/restart persistence all passed.

### Explicitly out of scope

No live GigaChat, Telegram, payments provider, scheduler, automatic debit, real money movement or browser automation. The reminder endpoint is read-only. Browser E2E with Chromium/Playwright and versioned ORM migrations remain follow-up work.
