.PHONY: test lint validate compose-up compose-down

test:
	python -m pytest

lint:
	python -m ruff check shared core ticketing notification tests
	cd web && npm install && npm run build

validate:
	python -m pytest
	python -m ruff check shared core ticketing notification tests
	docker compose --env-file .env.example config

compose-up:
	docker compose --env-file .env.example up --build -d

compose-down:
	docker compose --env-file .env.example down
