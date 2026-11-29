.PHONY: install run test lint demo-data evaluate bot
install:
	python -m pip install -e ".[dev,ai,telegram]"
run:
	uvicorn splitlab.api:app --reload
test:
	pytest
lint:
	ruff check src tests scripts
demo-data:
	python scripts/generate_demo_data.py
evaluate:
	python scripts/evaluate_demo_data.py
bot:
	python -m splitlab.telegram_bot
