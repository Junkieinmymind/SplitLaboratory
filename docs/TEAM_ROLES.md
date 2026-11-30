# Распределение работы для команды из шести человек

| Участник | Роль | Ответственность | AI-профиль |
|---|---|---|---|
| Product Owner / Team Lead | Человек-координатор | Ценность продукта, приоритеты, backlog, решения по спорным изменениям, защита | Принимает решения и merge |
| @susejjj | Backend Developer | FastAPI, контракты, Tortoise ORM, SQLite, интеграция | [Backend Engineer](../.github/agents/backend-engineer.agent.md) |
| @ksenia-chop | Risk & Data Analyst | Формула лимита, синтетические данные, метрики, объяснимость | [Risk & Data Analyst](../.github/agents/risk-data-analyst.agent.md) |
| @kraxmal123097 | AI Engineer | GigaChat, LangGraph, промпты, Reminder Agent, ограничения LLM | [AI Integration Engineer](../.github/agents/ai-integration-engineer.agent.md) |
| @LirikaLis | Frontend / Telegram UX | Веб-интерфейс, Telegram-бот, пользовательские сценарии | [Frontend & Telegram UX](../.github/agents/frontend-telegram-ux.agent.md) |
| @KotesNaiomnik | QA / DevOps | Тесты, Docker, CI, регрессия, надёжность демо | [QA & DevOps Engineer](../.github/agents/qa-devops-engineer.agent.md) |

## GitHub-доступ

На 30.11.2026 проверено:
- @susejjj — Write.
- @ksenia-chop — Write.
- @kraxmal123097 — Write.
- @LirikaLis — Write.
- @KotesNaiomnik — Read; перед push/PR необходимо выдать Write.

## Как работаем вместе

- Каждая задача оформляется GitHub Issue с владельцем-человеком, одним основным AI-профилем и критериями приёмки.
- Каждый участник и его AI работают в отдельной ветке; изменения попадают в общую кодовую базу через Pull Request.
- AI не заменяет владельца-человека: именно участник отвечает за проверку, тесты и передачу результата.
- Контракты API заранее согласуются с Backend, Frontend и AI Engineer.
- Изменения риск-формулы согласовываются с Product Owner и Risk & Data Analyst.
- LLM не может изменять числовые поля решения или принимать решение вместо Python Risk Engine.
- Общая файловая память — в `docs/agent-context/`; её источники истины и правила обновления описаны в [README](agent-context/README.md).
- Не коммитить .env, токены, пароли и персональные данные.

Полный порядок координации и запуска профилей описан в [TEAM_AGENT_PROTOCOL.md](TEAM_AGENT_PROTOCOL.md) и [agent kickoff](agent-context/KICKOFF.md).
