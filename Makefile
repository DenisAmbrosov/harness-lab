.PHONY: check lint format-check types test

check: lint format-check types test

lint:
	uv run ruff check .

format-check:
	uv run ruff format --check .

types:
	uv run mypy

test:
	uv run pytest -q
