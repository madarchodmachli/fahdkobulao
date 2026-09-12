.PHONY: bootstrap build up down logs test smoke ingest reset

bootstrap:
	python scripts/bootstrap_assets.py
	test -f .env || cp .env.example .env

build:
	docker compose build

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f api ui

test:
	docker compose run --rm api pytest -q

smoke:
	python scripts/smoke_test.py

ingest:
	curl -X POST http://localhost:8000/corpus/ingest

reset:
	docker compose down -v
	docker compose up -d --build

