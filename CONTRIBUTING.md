# Как внести изменения

1. Создай виртуальное окружение и установи dev-зависимости:
   python -m venv .venv
   source .venv/bin/activate
   Для Windows PowerShell: .venv\\Scripts\\Activate.ps1
   pip install -e ".[dev]"
2. Создай ветку feature/name.
3. Добавь тесты к новой логике.
4. Выполни pytest и ruff check src tests scripts.
5. Открой Pull Request с описанием изменения, тестов и рисков.
6. Не отправляй в GitHub секреты и реальные данные.

Для AI/GigaChat и Telegram установи pip install -e ".[ai,telegram]".
