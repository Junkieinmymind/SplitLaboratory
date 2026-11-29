# SplitLab — BNPL Learning Ecosystem

**SplitLab** — учебный BNPL-прототип: маркетплейс вымышленных товаров, прозрачный расчёт демонстрационного лимита, объяснение результата и симулятор четырёх недельных платежей.

> Только образовательный проект. Здесь нет реальных займов, кредитного скоринга, списаний или платёжных интеграций. Используйте исключительно синтетические данные.

## Что уже реализовано

- Веб-интерфейс: каталог, калькулятор лимита, симулятор платежей.
- Детерминированный underwriting на Python и отдельный explainability-слой.
- Опциональная интеграция GigaChat и оркестрация через LangGraph.
- Шаблонный fallback — приложение запускается даже без API-ключа.
- Симулятор распределяет сумму ровно на четыре платежа и показывает даты/задержки.
- FastAPI, SQLite-счётчики событий, дополнительный Telegram-бот.
- Docker, GitHub Actions, pytest и 50 синтетических контрольных сценариев.

## Быстрый запуск

Требуется Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
pip install -e ".[dev]"
uvicorn splitlab.api:app --reload
```

Открой http://127.0.0.1:8000. Документация API: http://127.0.0.1:8000/docs.

## Полная установка дополнительных модулей

```bash
pip install -e ".[dev,ai,telegram]"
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
pytest
ruff check src tests scripts
python scripts/generate_demo_data.py
```

CSV-файл data/demo_cases.csv содержит 50 синтетических примеров с ожидаемыми лимитами и решениями.

## Docker

```bash
docker compose up --build
```

Приложение будет доступно на http://localhost:8000. Для сохранения счётчиков используется Docker volume.

## API

| Метод | Путь | Назначение |
|---|---|---|
| GET | /api/health | Проверка состояния |
| GET | /api/products | Синтетический каталог |
| POST | /api/assess | Детерминированный расчёт и объяснение |
| POST | /api/simulate | Четыре платежа и задержки |
| GET | /api/metrics | Агрегированные счётчики событий |

## Структура

```text
src/splitlab/
  agents.py          # Underwriter -> Explainer; LangGraph optional
  api.py             # FastAPI endpoints
  config.py          # environment settings
  explanations.py    # GigaChat + safe fallback
  risk.py            # deterministic risk/limit rules
  schemas.py         # Pydantic contracts
  simulator.py       # four-week schedule
  store.py           # privacy-minimal SQLite metrics
  telegram_bot.py    # optional aiogram bot
  static/            # web UI
data/                # synthetic products and 50 cases
docs/                # architecture, demo, roles, security, roadmap
tests/               # unit and API tests
```

## Команда и защита

См. [роли](docs/TEAM_ROLES.md), [архитектуру](docs/ARCHITECTURE.md), [сценарий защиты](docs/DEMO_SCRIPT.md), [безопасность](docs/SECURITY.md) и [дорожную карту](docs/ROADMAP.md).

## Принцип безопасности

Underwriter рассчитывает все суммы и статусы. LLM может только сформулировать объяснение на основе уже рассчитанных значений. Анкеты не сохраняются; SQLite хранит только тип и результат события. Полный список ограничений — в docs/SECURITY.md.
