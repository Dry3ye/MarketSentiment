SHELL := /bin/bash
API = PYTHONPATH=$(PYTHONPATH) .venv/bin/uvicorn services.api.main:app --port 8000 $(if $(wildcard .env),--env-file .env)
PYTHONPATH := packages/contracts/python

.PHONY: install dev api web test build-web docker clean

install:
	python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
	cd apps/web && npm ci

dev:
	$(API) & api=$$!; \
	(cd apps/web && exec node_modules/.bin/vite --host 127.0.0.1 --strictPort) & web=$$!; \
	trap 'kill $$api $$web 2>/dev/null || true' EXIT; \
	wait -n

api:
	$(API)

web:
	cd apps/web && npm run dev

test:
	PYTHONPATH=$(PYTHONPATH) .venv/bin/python -m pytest

build-web:
	cd apps/web && npm run build

docker:
	docker compose up --build

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	rm -rf apps/web/dist
