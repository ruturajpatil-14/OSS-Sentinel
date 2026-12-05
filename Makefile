.PHONY: setup up down migrate demo ingest features train score index test lint status user cloud-cost cloud-plan cloud-status verify-cleanup
PYTHON ?= python3
COMPOSE ?= docker compose
PACKAGES ?=
MODEL_VERSION ?= champion
CLOUD_TERRAFORM = terraform -chdir=infrastructure/cloud_live
CLOUD_PLAN ?= $(CURDIR)/.state/cloud.tfplan

setup:
	$(PYTHON) -m venv .venv
	.venv/bin/python -m pip install --require-hashes -r requirements-dev.txt
	npm --prefix frontend ci

up:
	$(COMPOSE) up -d --build postgres migrate api worker frontend

down:
	$(COMPOSE) down

migrate:
	$(COMPOSE) run --rm migrate

demo: up
	$(COMPOSE) exec -T api python scripts/create_fixtures.py
	$(COMPOSE) exec -T api python -m backend.app.cli ingest --fixture .state/fixtures.json
	$(COMPOSE) exec -T api python -m backend.app.cli index

ingest:
	$(COMPOSE) --profile real-data run --rm ingest python -m backend.app.cli ingest $(PACKAGES)

features:
	$(COMPOSE) --profile analytics run --rm spark

train:
	$(COMPOSE) --profile analytics run --rm spark python -m ml_engine.training train

score:
	$(COMPOSE) --profile analytics run --rm spark python -m ml_engine.training score --version $(MODEL_VERSION)

index:
	$(COMPOSE) exec -T api python -m backend.app.cli index

user:
	$(COMPOSE) exec -T -e SENTINEL_USER_PASSWORD api python -m backend.app.cli user $(EMAIL) --role $(or $(ROLE),analyst)

test:
	.venv/bin/python -m pytest

lint:
	.venv/bin/ruff check .
	.venv/bin/ruff format --check .
	npm --prefix frontend run lint

status:
	$(COMPOSE) ps

cloud-cost:
	$(PYTHON) scripts/cloud_cost.py

cloud-plan:
	mkdir -p .state
	$(CLOUD_TERRAFORM) init -input=false
	$(CLOUD_TERRAFORM) plan -input=false -out="$(CLOUD_PLAN)"

cloud-status:
	.venv/bin/python scripts/cloud_session.py status "$(SESSION)"

verify-cleanup:
	.venv/bin/python scripts/cloud_session.py verify-cleanup "$(SESSION)"
