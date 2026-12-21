.PHONY: install dev check lint format test doctor

install:
	python -m pip install -e ".[dev]"

dev:
	python -m uvicorn rxb.main:app --reload --app-dir src

check: lint format test

lint:
	ruff check src tests

format:
	ruff format --check src tests

test:
	pytest

doctor:
	python scripts/doctor.py
