# SplitLab — карта проекта и журнал изменений

> Снимок на 5 декабря 2026 года. Документ сводит в одном месте фактическое состояние GitHub Issues, Pull Requests, реализованного кода и оставшихся продуктовых работ.
>
> Источник статуса конкретной задачи — соответствующий GitHub Issue/PR. Этот обзор не заменяет их и не объявляет запланированную функциональность реализованной.

## 1. Сводка состояния

| Направление | Состояние | Что подтверждено |
|---|---|---|
| Базовый веб-прототип | Готово | Каталог из 5 синтетических товаров, расчёт лимита, объяснение, симулятор 4 платежей |
| Python / зависимости | Готово | Python 3.12, uv 0.13.10, pyproject.toml, uv.lock |
| База данных | Частично | SQLite + Tortoise ORM для demo_events; кошельков, заказов и платежей ещё нет |
| Risk Engine | Готово для учебных правил | Детерминированная формула и 59 frozen synthetic benchmark cases |
| Underwriter / Explainer | Частично | Underwriter работает; Explainer использует шаблонный fallback, GigaChat опционален |
| Reminder Agent | Не реализован | Есть спецификация и Issue #4 |
| Пользовательский интерфейс | Частично | Каталог, калькулятор и симулятор; нет экранов реального состояния кошелька/заказов/истории |
| Docker / CI / smoke | Готово для текущего прототипа | Docker healthcheck, API smoke, проверка SQLite persistence и сборки wheel |
| Общая память AI-разработки | Готово | docs/agent-context/ и 5 ролевых Copilot-профилей |
| Продуктовое исследование | Требует подтверждения | В репозитории пока нет достаточных артефактов интервью/JTBD и пользовательских тестов |

## 2. Завершённые работы и что изменилось

| Работа | GitHub-связь | Что внесено | Результат |
|---|---|---|---|
| Базовый SplitLab prototype | [PR #1](https://github.com/Junkieinmymind/SplitLaboratory/pull/1) | FastAPI-приложение, статический веб-интерфейс, каталог, расчёт лимита, симулятор | Влито в main |
| Управление Python-зависимостями | [Issue #7](https://github.com/Junkieinmymind/SplitLaboratory/issues/7), [PR #8](https://github.com/Junkieinmymind/SplitLaboratory/pull/8) | Переход на uv, lock-файл, Docker/CI через locked dependencies; Python 3.12 | Issue закрыт, PR merged |
| ORM для событий | [Issue #9](https://github.com/Junkieinmymind/SplitLaboratory/issues/9), [PR #10](https://github.com/Junkieinmymind/SplitLaboratory/pull/10) | Tortoise ORM и модель DemoEvent, async-запись событий и метрики, сохранение совместимости demo_events | Issue закрыт, PR merged |
| Общая память AI-разработки | [Issue #11](https://github.com/Junkieinmymind/SplitLaboratory/issues/11), [PR #12](https://github.com/Junkieinmymind/SplitLaboratory/pull/12) | docs/agent-context/, правила контекста, handoff и 5 ролевых Copilot-профилей | Issue закрыт, PR merged |
| Целевая спецификация MVP | [Issue #13](https://github.com/Junkieinmymind/SplitLaboratory/issues/13), PR #14 | Документы целевой архитектуры, API, БД и продуктовых решений | Issue закрыт; спецификация описывает целевое состояние, не факт реализации |
| Аудит и hardening | [PR #15](https://github.com/Junkieinmymind/SplitLaboratory/pull/15) | Строгая валидация целочисленных финансовых полей, async-вызов Risk Engine, DB-aware health, ресурсы каталога, эффективные счётчики, исправления документации | Влито в интеграционную цепочку, затем в main |
| QA, Docker smoke и независимый benchmark | [PR #18](https://github.com/Junkieinmymind/SplitLaboratory/pull/18) | Docker smoke, healthcheck, проверка сохранности SQLite после перезапуска, wheel asset check, 50 frozen benchmark cases + 9 boundary cases | Влито через PR #15 в интеграционную цепочку и далее в main |

### Результаты качества, уже подтверждённые в CI

- 59/59 синтетических сценариев совпадают с утверждёнными учебными правилами: 50 основных + 9 граничных.
- Benchmark — это **rule-conformance**, а не predictive accuracy реальной кредитной модели и не доказательство fairness.
- Docker smoke проверяет health, каталог, assessment, четыре платежа, metrics и сохранность SQLite после рестарта контейнера.
- Последний проверенный CI на main: [run #154 — success](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/47494153823), commit fe519b4f.

## 3. Активные функциональные задачи

| Issue | Направление / ответственный | Статус на 05.12.2026 | Что должно быть сделано | Зависимости / ограничения |
|---|---|---|---|---|
| [#2](https://github.com/Junkieinmymind/SplitLaboratory/issues/2) | Backend — @Ksenia-chop | **Открыта · P0** | Tortoise-модели wallets, wallet_transactions, orders, payment_plans, installments, payments; атомарные операции, idempotency, баланс и история | Главный backend-блокер для полного сценария. Сейчас в runtime только demo_events |
| [#3](https://github.com/Junkieinmymind/SplitLaboratory/issues/3) | Risk & Data — @susejjj | **Реализация уже в main; Issue открыт** | Проверить итоговый benchmark report и актуализировать статус задачи | Код независимого benchmark включён через PR #18; не создавать параллельную реализацию. PR #17 оставлен открытым как исходная работа участника |
| [#4](https://github.com/Junkieinmymind/SplitLaboratory/issues/4) | AI Integration — @KotesNaiomnik | **Открыта · P1** | Детерминированное формирование upcoming/overdue reminders по backend facts, идемпотентность, fallback и тесты | Интеграция с БД зависит от сущностей платежей из #2. Не добавлять скрытый clock/tick и фоновую Telegram-отправку |
| [#5](https://github.com/Junkieinmymind/SplitLaboratory/issues/5) | Frontend / Telegram UX — @LirikaLis | **Открыта · P1** | Цельный UI-путь: баланс, покупка, график, история и уведомления; состояния загрузки и ошибок | Wallet/history/reminders подключать только к фактическим endpoints из #2/#4; React/Vite пока отложены |
| [#6](https://github.com/Junkieinmymind/SplitLaboratory/issues/6) | QA / DevOps — @kraxmal123097 | **Открыта · P1** | Полный E2E-набор для wallet/order/payment/reminder после появления соответствующего runtime | QA текущего прототипа, Docker smoke, healthcheck и persistence уже включены в main через #15/#18. Полный BNPL E2E пока заблокирован отсутствующими endpoints |

### Важные правила проекта

- Не считать виртуальный кошелёк, покупку, исполнение платежа или Reminder Agent готовыми, пока соответствующий код и тесты не появились в целевой ветке.
- Не использовать реальные деньги, реальные финансовые анкеты и PII; только синтетические данные и виртуальные значения.
- Денежные значения в новых финансовых сущностях — целые minor units; не использовать float.
- Risk Engine остаётся детерминированным. LLM не определяет и не меняет лимит, суммы, даты или статусы.
- Issue #3 нужно синхронизировать с уже влитым benchmark, прежде чем начинать новую реализацию.

## 4. Открытые PR участников

| PR | Автор / направление | Состояние | Комментарий |
|---|---|---|---|
| [PR #16](https://github.com/Junkieinmymind/SplitLaboratory/pull/16) | @kraxmal123097 — QA / DevOps | Open | Первоначальная работа участника. Пересекающиеся Docker smoke/health/persistence изменения уже консолидированы в main через #15/#18. PR оставлен открытым; автоматически не закрывать |
| [PR #17](https://github.com/Junkieinmymind/SplitLaboratory/pull/17) | @susejjj — Risk & Data | Open | Первоначальная работа участника по benchmark. Исполняемая реализация benchmark уже в main через #18. PR оставлен открытым для сохранения авторской истории; не запускать дублирующую реализацию |

## 5. Продуктовые задачи хакатона, не закрытые текущими Issues

Эти результаты нужны для защиты, но их нельзя объявлять выполненными только на основании кода.

| Направление | Текущая подтверждённость | Что ещё необходимо собрать |
|---|---|---|
| Целевая аудитория и JTBD | Гипотеза, не подтверждённое исследование | Сегменты, интервью/наблюдения, проблемные ситуации, выводы |
| Аналоги и конкуренты | Сравнение подготовлено для презентации, но требует верификации и фиксации в репозитории | Источники, сравнительная таблица, сильные/слабые стороны и доказуемое УТП |
| Пользовательское тестирование | Протоколы в репозитории не обнаружены | Участники из ЦА, методика, сценарии, метрики, отзывы и изменения после тестов |
| Проверка GigaChat | Live-вызов не подтверждён | Тест в разрешённом окружении с корректными credentials/сертификатами; fallback должен оставаться рабочим |
| Daily / Demo / Retro | История проведения не зафиксирована в репозитории | Короткие записи встреч, решения, блокеры и итоги спринтов |
| Финальная демонстрация | Есть сценарий текущего прототипа | После доработок — полный пользовательский путь, чистый Docker-запуск и резервная запись |
| Финальная презентация | Есть промежуточный шаблон/черновик | Обновить фактами финального MVP, пользовательскими результатами и доказательствами вклада команды |

Не создавай дублирующие Issues автоматически: используй текущие #2–#6 и существующую документацию. Дополнительные задачи заводить только если для них действительно нужен отдельный владелец и жизненный цикл.

## 6. План работ и зависимости

**#2 Backend wallet / ledger**
- #4 Reminder Agent: интеграция с фактическими installment/payment status.
- #5 Frontend: баланс, покупки, история и график.
- #6 QA: сквозные проверки полного сценария.

**#3 Risk benchmark**
- Реализация уже включена в main через PR #18; нужна синхронизация статуса Issue.

**Продуктовое исследование / конкуренты / пользовательские тесты**
- Нужны доказательства ценности и улучшения к финальной защите.

Рекомендуемая последовательность интеграции: backend-контракт и данные (#2) → Reminder Agent и UI-интеграция (#4/#5) → полный E2E и регрессия (#6). Независимые части #4 и #5 можно разрабатывать параллельно на согласованных контрактах/fixtures, но не выдавать fixtures за рабочий backend.

## 7. Журнал ключевых изменений

| Дата | Изменение | Где отражено |
|---|---|---|
| 28.11.2026 | Создан репозиторий SplitLaboratory | GitHub repository |
| 05.12.2026 | PR #18 объединён в audit-ветку PR #15 (merge 6c4950e5) | [PR #18](https://github.com/Junkieinmymind/SplitLaboratory/pull/18) |
| 05.12.2026 | PR #15 объединён в общую интеграционную ветку (merge 3f7fbf7c) | [PR #15](https://github.com/Junkieinmymind/SplitLaboratory/pull/15) |
| 05.12.2026 | Stacked chain объединена в main: #12 → #10 → #8 → #1; финальный merge PR #1 — 311c5e1d | [PR #12](https://github.com/Junkieinmymind/SplitLaboratory/pull/12), [PR #10](https://github.com/Junkieinmymind/SplitLaboratory/pull/10), [PR #8](https://github.com/Junkieinmymind/SplitLaboratory/pull/8), [PR #1](https://github.com/Junkieinmymind/SplitLaboratory/pull/1) |
| 05.12.2026 | Обновлён снимок состояния проекта после интеграции в main | [CURRENT_STATE.md](agent-context/CURRENT_STATE.md) |
| 05.12.2026 | Последний CI для текущего main прошёл успешно | [Actions run #154](https://github.com/Junkieinmymind/SplitLaboratory/actions/runs/47494153823) |

## 8. Быстрые ссылки

- [Репозиторий](https://github.com/Junkieinmymind/SplitLaboratory)
- [Все Issues](https://github.com/Junkieinmymind/SplitLaboratory/issues)
- [Все Pull Requests](https://github.com/Junkieinmymind/SplitLaboratory/pulls)
- [GitHub Actions](https://github.com/Junkieinmymind/SplitLaboratory/actions)
- [Текущее состояние](agent-context/CURRENT_STATE.md)
- [Целевая спецификация MVP](mvp-spec/README.md)
- [README и запуск](../README.md)
- [Сценарий демонстрации](DEMO_SCRIPT.md)
