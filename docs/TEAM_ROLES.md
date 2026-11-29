# Распределение работы для команды из шести человек

| Участник | Роль | Ответственность | AI-профиль |
|---|---|---|---|
| 1 | Product Owner / Team Lead | Ценность продукта, приоритеты, backlog, решения по спорным изменениям, защита | Человеческий координатор |
| 2 | Backend Developer | FastAPI, контракты, SQLite, интеграция модулей | [Backend Engineer](../.github/agents/backend-engineer.agent.md) |
| 3 | Risk & Data Analyst | Формула лимита, синтетические данные, метрики, объяснимость | [Risk & Data Analyst](../.github/agents/risk-data-analyst.agent.md) |
| 4 | AI Engineer | GigaChat, LangGraph, промпты, ограничения LLM | [AI Integration Engineer](../.github/agents/ai-integration-engineer.agent.md) |
| 5 | Frontend / Telegram UX | Веб-интерфейс, Telegram-бот, пользовательские сценарии | [Frontend & Telegram UX](../.github/agents/frontend-telegram-ux.agent.md) |
| 6 | QA / DevOps | Тесты, Docker, CI, регрессия, надёжность демо | [QA & DevOps Engineer](../.github/agents/qa-devops-engineer.agent.md) |

## Как работаем вместе

- Каждая задача оформляется GitHub Issue с владельцем-человеком, одним основным AI-профилем и критериями приёмки.
- Каждый участник и его AI работают в отдельной ветке; изменения попадают в общую кодовую базу через Pull Request.
- AI не заменяет владельца-человека: именно участник отвечает за проверку, тесты и передачу результата.
- Контракты API заранее согласуются с Backend, Frontend и AI Engineer.
- Изменения риск-формулы согласовываются с Product Owner и Risk & Data Analyst.
- LLM не может изменять числовые поля решения или принимать решение вместо Python Risk Engine.
- Не коммитить .env, токены, пароли и персональные данные.

Полный порядок координации и запуск профилей описаны в [TEAM_AGENT_PROTOCOL.md](TEAM_AGENT_PROTOCOL.md).
