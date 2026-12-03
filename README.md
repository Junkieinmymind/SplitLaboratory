# SplitLab — BNPL Learning Ecosystem

**SplitLab** — учебный BNPL-прототип: маркетплейс вымышленных товаров, прозрачный расчёт демонстрационного лимита, объяснение результата и симулятор четырёх недельных платежей.

> Только образовательный проект. Здесь нет реальных займов, кредитного скоринга, списаний или платёжных интеграций. Используйте исключительно синтетические данные.

## Что уже реализовано

- Веб-интерфейс: каталог, калькулятор лимита, симулятор платежей.
- Детерминированный underwriting на Python и отдельный explainability-слой.
- Опциональная интеграция GigaChat и оркестрация через LangGraph.
- Шаблонный fallback — приложение запускается даже без API-ключа.
- Симулятор распределяет сумму ровно на четыре платежа и показывает даты/задержки.
- FastAPI, SQLite-счётчики событий через Tortoise ORM, дополнительный Telegram-бот.
- Docker, GitHub Actions, pytest и 50 синтетических контрольных сценариев.

## Управление Python-проектом

Для Python-зависимостей используется [uv](https://docs.astral.sh/uv/). Версия Python для команды закреплена в `.python-version`, а точные версии зависимостей — в `uv.lock`.

Требуется Python 3.12 и uv 0.13.10 или совместимая версия из диапазона, указанного в `pyproject.toml`.

Установи uv по [официальной инструкции](https://docs.astral.sh/uv/getting-started/installation/). Затем из корня репозитория выполни:

```bash
uv python install
uv sync --locked --extra dev
```

Запуск приложения:

```bash
uv run --locked uvicorn splitlab.api:app --reload
```

Открой http://127.0.0.1:8000. Документация API: http://127.0.0.1:8000/docs.

Активация виртуального окружения вручную не требуется: `uv run` использует проектное окружение `.venv`.

## Полная установка дополнительных модулей

Чтобы установить инструменты разработки, GigaChat/LangGraph и Telegram-бота:

```bash
uv sync --locked --all-extras
cp .env.example .env
```

Укажи GIGACHAT_CREDENTIALS, если у команды есть разрешённый ключ API. Не добавляй ключ в Git. Без него Explainer автоматически использует шаблонное объяснение. Для Telegram задай TELEGRAM_BOT_TOKEN.

GigaChat SDK требует корректно настроенных сертификатов НУЦ Минцифры. Не отключай проверку TLS. Актуальные настройки подключения смотри в [официальной документации GigaChat](https://developers.sber.ru/docs/ru/gigachain/tools/python/gigachat).

## Демонстрационная формула лимита

Обозначения: I — доход в месяц, E — расходы, O — другие обязательства.

1. Свободный доход: D = max(I - E - O, 0).
2. Базовый лимит: L0 = min(0.30 × D, 30 000).
3. Коэффициент истории: 1.00 — платежи вовремя; 0.75 — истории нет; 0.40 — были просрочки.
4. Итоговый лимит L округляется вниз до ближайших 100 ₽.
5. Покупка проходит только при L ≥ 1 000 ₽ и сумме покупки не выше L.

Пример: доход 90 000 ₽, расходы 35 000 ₽, обязательства 10 000 ₽ дают свободный доход 45 000 ₽. Базовый лимит — 13 500 ₽. При отсутствии истории: 13 500 × 0,75 = 10 125 ₽, после округления — **10 100 ₽**.

Это условная учебная эвристика, а не банковская политика или реальная модель кредитного риска.

## Проверки

```bash
uv lock --check
uv run --locked --extra dev pytest
uv run --locked --extra dev ruff check src tests scripts
uv run --locked python scripts/generate_demo_data.py
uv run --locked python scripts/evaluate_demo_data.py
```

CSV-файл `data/demo_cases.csv` содержит 50 синтетических регрессионных примеров. Сейчас они генерируются тем же `calculate_limit`, который проверяют, поэтому это проверка самосогласованности, а не независимая оценка точности модели. Независимую разметку и метрики должен дать отдельный benchmark из Issue #3.

## Makefile

Часто используемые команды доступны через Makefile:

- `make install` — основное окружение с dev-инструментами.
- `make install-all` — все дополнительные модули.
- `make run` — запуск приложения.
- `make test` и `make lint` — проверки.
- `make lock` и `make check-lock` — обновление и проверка lock-файла.

## Docker

```bash
docker compose up --build
```

Приложение будет доступно на http://localhost:8000. Для сохранения счётчиков используется Docker volume. В образе зависимости устанавливаются из `uv.lock` в locked-режиме.

## Database

SQLite access is implemented with Tortoise ORM. The current `demo_events` table is mapped in `src/splitlab/models.py`. The app safely creates the table when missing and keeps an existing table intact so earlier event metrics remain available. Database schema changes for accounts, purchases and installments are handled as a separate planned backend change.

## API

| Метод | Путь | Назначение |
|---|---|---|
| GET | /api/health | Проверка состояния |
| GET | /api/products | Синтетический каталог |
| POST | /api/assess | Детерминированный расчёт и объяснение |
| POST | /api/simulate | Четыре платежа и задержки |
| GET | /api/metrics | Агрегированные счётчики событий |

## Общая файловая память AI

Общий контекст для участников и AI-помощников хранится в `docs/agent-context/`: текущее состояние, принятые решения, планы по Issues и стартовые prompts. Все AI-профили обязаны читать эти файлы перед работой. Правила обновления и источники истины описаны в [README общей памяти](docs/agent-context/README.md).

## Командные AI-агенты

В репозитории подготовлены пять профильных Copilot agents: Backend Engineer, Risk & Data Analyst, AI Integration Engineer, Frontend & Telegram UX и QA & DevOps Engineer. Профили лежат в .github/agents/.

Как запускать их в GitHub Copilot или подключать к другим AI-инструментам, как распределять задачи и передавать результаты между агентами — см. [протокол совместной работы](docs/TEAM_AGENT_PROTOCOL.md), [шаблон задачи](docs/AGENT_TASK_TEMPLATE.md) и [шаблон передачи](docs/AGENT_HANDOFF_TEMPLATE.md).

Каждому AI не предоставляется автоматический доступ к аккаунтам других участников: каждый участник отдельно подключает свой инструмент к репозиторию. Общая точка координации — GitHub Issues и Pull Requests.

## Команда и защита

См. [роли](docs/TEAM_ROLES.md), [архитектуру](docs/ARCHITECTURE.md), [сценарий защиты](docs/DEMO_SCRIPT.md), [безопасность](docs/SECURITY.md) и [дорожную карту](docs/ROADMAP.md).

## Принцип безопасности

Underwriter рассчитывает все суммы и статусы. LLM может только сформулировать объяснение на основе уже рассчитанных значений. Анкеты не сохраняются; SQLite хранит только тип и результат события. Полный список ограничений — в docs/SECURITY.md.


## Целевая спецификация MVP

Для развития текущего прототипа подготовлен RFC с целевой архитектурой, схемой БД, REST API v1 и командными границами: [docs/mvp-spec/README.md](docs/mvp-spec/README.md).

Это целевое состояние, а не утверждение, что все функции уже реализованы. Решения Product Owner зафиксированы в [журнале решений](docs/agent-context/DECISIONS.md); реализации C1/C2/C5 и доменных модулей пока нет. Текущие API и ограничения безопасности описывают только фактически работающий прототип.
