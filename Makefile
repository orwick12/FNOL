.DEFAULT_GOAL := help

# The project's own virtualenv (Python 3.11 — the system python3 is newer and the
# pins do not build against it). If it is missing, targets fail loudly rather than
# falling back to an interpreter that would run against different dependencies.
PY := .venv/bin/python

.PHONY: help install db seed run compile test check verify

help: ## List available targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "%-10s %s\n", $$1, $$2}'

install: ## Create .venv (Python 3.11) and install the pinned dependencies
	uv venv --python 3.11 .venv
	uv pip install --python $(PY) -r requirements.txt

db: ## Start the Postgres the app and the test suite both need (host port 5433)
	docker compose up -d db

seed: ## Create the schema, seed policies + the fraud ring, provision the read-only agent role
	$(PY) -m app.database.seed
	$(PY) -m app.database.seed_ring
	$(PY) -m app.agent.provision

run: ## Run the app with reload on :8000
	.venv/bin/uvicorn app.main:app --reload

compile: ## Byte-compile every source file (catches a syntax error without a database)
	$(PY) -m compileall -q app scripts tests

test: ## Run the pytest suite (needs `make db`; makes no live API calls)
	$(PY) -m pytest -q

check: compile test ## The gate - must pass before any change is called done

verify: check ## Alias for check
