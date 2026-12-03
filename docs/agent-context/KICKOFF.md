# Старт пяти AI-помощников SplitLab

Этот файл предназначен для участников команды. Каждый человек запускает собственного AI-помощника в своей IDE или AI-сервисе. Профиль роли находится в `.github/agents/`; общий контекст — в `docs/agent-context/`.

## Общие шаги для всех

1. Открой рабочую копию репозитория на ветке `feature/agent-shared-memory` — это общая интеграционная база для текущего набора задач.
2. Установи окружение: `uv sync --locked --extra dev`.
3. Открой профиль своей роли из таблицы ниже.
4. В Copilot Chat / поддерживаемой IDE выбери соответствующий workspace agent. В Claude, ChatGPT или GigaChat передай файл профиля и этот общий контекст.
5. Передай агенту свой GitHub Issue и попроси выполнить стартовый prompt из плана.
6. Используй утверждённые контракты `docs/mvp-spec/` без повторного согласования. Краткий план и открытые технические вопросы публикуй в существующем функциональном Issue; новые contract/business-rule изменения без решения Product Owner не вноси. Не создавай approval-only Issues.
7. Для задач, затрагивающих целевой MVP, прочитай docs/mvp-spec/README.md и относящиеся к роли документы. C1/C2/C5/C7 уже приняты как целевые решения, C6 отклонено; используй DECISIONS_PENDING.md для отложенных функций. Не открывай новые Issues только ради голосования или повторного согласования.

## Ветки и Pull Requests — единое правило для текущего спринта

У каждого участника своя ветка, созданная **от `feature/agent-shared-memory`**, и свой Pull Request **в `feature/agent-shared-memory`**. Эта ветка уже содержит цепочку `uv` → Tortoise ORM → общую память. Старые инструкции в тексте Issues с базой `feat/splitlab-demo-platform` устарели и для текущего спринта не применяются. Не направляй PR в `main` и не вливай его самостоятельно.

| Участник | Имя ветки | Issue |
|---|---|---|
| @Ksenia-chop | `feature/SL-backend-wallet-ledger` | #2 |
| @susejjj | `feature/SL-risk-independent-benchmark` | #3 |
| @KotesNaiomnik | `feature/SL-reminder-agent` | #4 |
| @LirikaLis | `feature/SL-frontend-wallet-reminders` | #5 |
| @kraxmal123097 | `feature/SL-e2e-qa-docker` | #6 |

Перед созданием ветки синхронизируй `feature/agent-shared-memory` (`git pull`). В PR укажи `Closes #<номер задачи>`, кратко перечисли изменения и реальные команды проверок.

## Направления и стартовые задания

### 1. Backend — @Ksenia-chop

- Профиль: [Backend Engineer](../../.github/agents/backend-engineer.agent.md)
- Issue: [#2 — учебные счета и журнал платежей](https://github.com/Junkieinmymind/SplitLaboratory/issues/2)
- План: [SL-02](plans/SL-02-backend-wallet-ledger.md)

**Стартовый prompt:**

> Ты — Backend Engineer SplitLab. Прочитай AGENTS.md, docs/agent-context/README.md, CURRENT_STATE.md, DECISIONS.md, свой план и GitHub Issue #2. Учти, что PR #10 вводит Tortoise ORM для DemoEvent и остаётся открытым, но его код уже включён в текущую базовую ветку. Используй утверждённые целевые контракты docs/mvp-spec/DATABASE.md и docs/mvp-spec/API.md как исходную спецификацию. Сверь их с существующей моделью DemoEvent и миграционными ограничениями, затем реализуй относящиеся к Issue #2 модели `wallets`, `wallet_transactions`, `orders`, `payment_plans`, `installments` и `payments` с атомарными операциями и тестами в своей ветке. Не придумывай новые поля и endpoints вне контракта; если найдёшь неразрешимое противоречие, опиши его в существующем Issue #2, не создавая отдельный Issue для согласования.

### 2. Risk & Data — @susejjj

- Профиль: [Risk & Data Analyst](../../.github/agents/risk-data-analyst.agent.md)
- Issue: [#3 — независимый benchmark 50 заявок](https://github.com/Junkieinmymind/SplitLaboratory/issues/3)
- План: [SL-03](plans/SL-03-risk-benchmark.md)

**Стартовый prompt:**

> Ты — Risk & Data Analyst SplitLab. Прочитай общую файловую память, свой профиль и Issue #3. Проверь генератор CSV и evaluator, объясни circular validation и предложи независимую decision table для 50 синтетических сценариев. Подготовь независимую эталонную таблицу, матрицу граничных случаев и способ расчёта метрик в существующем Issue #3. Не используй `calculate_limit` для генерации ожидаемых меток и не меняй `risk.py` или коэффициенты. Зафиксируй предпосылки и предложи независимую разметку в рамках Issue #3.

### 3. AI Integration — @KotesNaiomnik

- Профиль: [AI Integration Engineer](../../.github/agents/ai-integration-engineer.agent.md)
- Issue: [#4 — Reminder Agent](https://github.com/Junkieinmymind/SplitLaboratory/issues/4)
- План: [SL-04](plans/SL-04-reminder-agent.md)

**Стартовый prompt:**

> Ты — AI Integration Engineer SplitLab. Прочитай общую память, профиль и Issue #4. Напиши проектный контракт Reminder Agent: какие поля графика платежей он читает, как детерминированно различает предстоящий и просроченный платёж, как обеспечивает идемпотентность и как формирует шаблонное напоминание. Согласуй поля с Backend и Frontend через Issue. Не додумывай даты/суммы и не отправляй реальные сообщения. Используй целевые контракты docs/mvp-spec/API.md и DATABASE.md как исходные; до появления backend-сущностей реализуй детерминированную чистую логику и тесты, не добавляя сетевую отправку и не выдумывая факты платежей.

### 4. Frontend / Telegram UX — @LirikaLis

- Профиль: [Frontend & Telegram UX](../../.github/agents/frontend-telegram-ux.agent.md)
- Issue: [#5 — баланс, график и уведомления](https://github.com/Junkieinmymind/SplitLaboratory/issues/5)
- План: [SL-05](plans/SL-05-frontend-wallet-ui.md)

**Стартовый prompt:**

> Ты — Frontend & Telegram UX SplitLab. Прочитай общую память, профиль и Issue #5. Составь карту экранов и UX-состояний для демо-баланса, покупки, четырёх платежей, истории и нейтрального напоминания. Перечисли необходимые endpoints/поля и согласуй контракт с Backend и AI Engineer до кодирования. Не реализуй Vite/Nginx в этой задаче: это отдельное архитектурное решение на будущее. Не храни финансовые поля в localStorage.

### 5. QA / DevOps — @kraxmal123097

- Профиль: [QA & DevOps Engineer](../../.github/agents/qa-devops-engineer.agent.md)
- Issue: [#6 — E2E и Docker smoke](https://github.com/Junkieinmymind/SplitLaboratory/issues/6)
- План: [SL-06](plans/SL-06-qa-e2e.md)

**Стартовый prompt:**

> Ты — QA & DevOps Engineer SplitLab. Прочитай общую память, профиль и Issue #6. Подготовь матрицу сквозных сценариев и тестовый план для каталога, оценки лимита, учебной покупки, четырёх платежей, просрочки, Reminder Agent, истории и Docker health check. У тебя есть Write-доступ. Используй `docs/mvp-spec/API.md` как утверждённый целевой контракт, но не отмечай целевые endpoints пройденными, пока они не реализованы. Проверь существующие pytest/Ruff/CI/Docker и добавь независимые smoke/E2E-проверки для реально существующих endpoints; для отсутствующих модулей зафиксируй блокирующие тест-сценарии в Issue #6. Отдельную ветку и PR создавай по общей таблице выше.

## Важные правила

- Человек-владелец проверяет и принимает результат AI.
- AI не должен менять чужие файлы без согласования владельца области.
- Каждый агент использует отдельную ветку и PR.
- Общие решения фиксируются в Issue и затем в DECISIONS.md после одобрения.
- Если профиль не отображается в GitHub Copilot, открой репозиторий в VS Code и используй workspace profile из `.github/agents/`; для другого AI передай текст профиля вручную.
- Не вставляй ключи GigaChat, Telegram tokens или другие секреты в prompt и общую память.
