# Команда SplitLab

Работаем вчетвером. Основные направления и первая очередь на 15 декабря 2026 года приведены ниже. Текущий статус и исполнителя конкретной задачи проверяйте в GitHub Issues.

| Участник | Основной профиль | Задача | Ревью |
|---|---|---|---|
| @Junkieinmymind | [Telegram UX](../.github/agents/telegram-ux.agent.md) | [#31](https://github.com/Junkieinmymind/SplitLaboratory/issues/31) Добавить /help и подсказку для неизвестной команды | @susejjj |
| @susejjj | [Frontend](../.github/agents/frontend.agent.md) | [#32](https://github.com/Junkieinmymind/SplitLaboratory/issues/32) Добавить навигацию по истории операций кошелька | @Junkieinmymind |
| @KotesNaiomnik | [Backend Engineer](../.github/agents/backend-engineer.agent.md) | [#33](https://github.com/Junkieinmymind/SplitLaboratory/issues/33) Стабилизировать пагинацию журнала кошелька | @kraxmal123097 |
| @kraxmal123097 | [QA & DevOps Engineer](../.github/agents/qa-devops-engineer.agent.md) | [#34](https://github.com/Junkieinmymind/SplitLaboratory/issues/34) Проверить переходы между страницами платежей без сети | @susejjj |

## Поддержка существующих модулей

- @Junkieinmymind сохраняет роль Product Owner, согласует приоритеты и отвечает за Telegram. Изменения бота проверяет другой участник.
- @susejjj сопровождает [Risk & Data Analyst](../.github/agents/risk-data-analyst.agent.md) по [#3](https://github.com/Junkieinmymind/SplitLaboratory/issues/3). Изменения формулы требуют согласования с Product Owner и независимой проверки тестов.
- @KotesNaiomnik принимает [#2](https://github.com/Junkieinmymind/SplitLaboratory/issues/2) и сохраняет [AI Integration Engineer](../.github/agents/ai-integration-engineer.agent.md) по [#4](https://github.com/Junkieinmymind/SplitLaboratory/issues/4). Сначала журнал, затем сверка оставшихся критериев по одному Issue за раз.
- @kraxmal123097 сохраняет QA и DevOps. Берёт воспроизведение пограничных сценариев и проверку CI. Модульные тесты пишут сами авторы изменений.

## Границы изменений

Веб-клиент находится в `src/splitlab/static/`, бот в `src/splitlab/telegram_bot.py`. Backend отвечает за API, ORM и транзакции. Изменения контракта обсуждаются с владельцами затронутых клиентов. Числовые решения принимает Python Risk Engine.

[Порядок работы и передачи задач](TEAM_START.md) · [Протокол](TEAM_AGENT_PROTOCOL.md) · [Старт AI](agent-context/KICKOFF.md)
