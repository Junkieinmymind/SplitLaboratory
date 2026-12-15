UV ?= uv

.PHONY: install install-all lock check-lock run test lint demo-data evaluate bot telegram

install:
	$(UV) sync --locked --extra dev

install-all:
	$(UV) sync --locked --all-extras

lock:
	$(UV) lock

check-lock:
	$(UV) lock --check

run:
	$(UV) run --locked python -m splitlab

test:
	$(UV) run --locked --extra dev pytest

lint:
	$(UV) run --locked --extra dev ruff check src tests scripts

demo-data:
	$(UV) run --locked python scripts/generate_demo_data.py

evaluate:
	$(UV) run --locked python scripts/evaluate_demo_data.py

bot:
	$(UV) run --locked --extra telegram python -m splitlab.telegram_bot

telegram:
	$(UV) run --locked --extra telegram python -m splitlab --telegram
