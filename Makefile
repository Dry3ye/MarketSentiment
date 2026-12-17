# Convenience targets. The single command a user needs is `make dev` (replay).
PYTHONPATH := packages/contracts/python

.PHONY: install dev api web test build-web docker clean

install:
	python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
	cd apps/web && npm install

dev:            ## replay mode: backend + frontend (no keys needed)
	PYTHONPATH=$(PYTHONPATH) RUN_MODE=replay REPLAY_SPEED=120 uvicorn services.api.main:app --port 8000 &
	cd apps/web && npm run dev

api:
	PYTHONPATH=$(PYTHONPATH) uvicorn services.api.main:app --port 8000

web:
	cd apps/web && npm run dev

test:
	PYTHONPATH=$(PYTHONPATH) python -m pytest

build-web:
	cd apps/web && npm run build

docker:
	docker compose up --build

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	rm -rf apps/web/dist
