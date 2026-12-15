# Команда SplitLab

На текущую итерацию выделен [персональный эмулятор](https://github.com/Junkieinmymind/SplitLaboratory/pull/41). Оценка для трёх направлений вместе — 12% плана. Вопрос о численности команды не блокирует разработку. Прежние #31–#34 сохраняются в истории и очереди. Текущий статус и исполнителя конкретной задачи проверяйте в GitHub Issues.

| Участник | Основной профиль | Задача | Ревью |
|---|---|---|---|
| @Junkieinmymind | [Telegram UX](../.github/agents/telegram-ux.agent.md) | [#42](https://github.com/Junkieinmymind/SplitLaboratory/pull/42) Релиз принят. Проверить вход и уведомления на телефоне | @susejjj |
| @susejjj | [Frontend](../.github/agents/frontend.agent.md) | [#39](https://github.com/Junkieinmymind/SplitLaboratory/issues/39) Управление датой | @Junkieinmymind |
| @KotesNaiomnik | [Backend Engineer](../.github/agents/backend-engineer.agent.md) | [#38](https://github.com/Junkieinmymind/SplitLaboratory/issues/38) Персональные часы и API | @kraxmal123097 |
| @kraxmal123097 | [QA & DevOps Engineer](../.github/agents/qa-devops-engineer.agent.md) | [#40](https://github.com/Junkieinmymind/SplitLaboratory/issues/40) Границы дат и изоляция | @susejjj |

## Поддержка существующих модулей

- @Junkieinmymind сохраняет роль Product Owner, согласует приоритеты и отвечает за Telegram. Изменения бота проверяет другой участник.
- @susejjj сопровождает [Risk & Data Analyst](../.github/agents/risk-data-analyst.agent.md) по [#3](https://github.com/Junkieinmymind/SplitLaboratory/issues/3). Изменения формулы требуют согласования с Product Owner и независимой проверки тестов.
- @KotesNaiomnik принимает [#2](https://github.com/Junkieinmymind/SplitLaboratory/issues/2) и сохраняет [AI Integration Engineer](../.github/agents/ai-integration-engineer.agent.md) по [#4](https://github.com/Junkieinmymind/SplitLaboratory/issues/4). Сначала персональные часы, затем оставшиеся задачи по одной.
- @kraxmal123097 сохраняет QA и DevOps. Берёт воспроизведение пограничных сценариев и проверку CI. Модульные тесты пишут сами авторы изменений.

## Границы изменений

Веб-клиент находится в `src/splitlab/static/`, бот в `src/splitlab/telegram_bot.py`. Backend отвечает за API, ORM и транзакции. Изменения контракта обсуждаются с владельцами затронутых клиентов. Числовые решения принимает Python Risk Engine.

[Порядок работы и передачи задач](TEAM_START.md) · [Протокол](TEAM_AGENT_PROTOCOL.md) · [Старт AI](agent-context/KICKOFF.md)
