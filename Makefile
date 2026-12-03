.PHONY: setup api web test build up down demo
setup:      ## one-time local install (Python 3.11+, Node 20+)
	cd backend && python -m venv .venv && .venv/bin/pip install -e ".[dev]" && .venv/bin/playwright install chromium
	cd frontend && npm ci
api:        ## API + in-process worker on :8000 (SQLite, no Redis needed)
	cd backend && .venv/bin/python -m jobbr.main
web:        ## web app on :3000
	cd frontend && npm run dev
test:       ## backend unit, API and browser end-to-end tests
	cd backend && .venv/bin/python -m pytest tests -q
build:
	cd frontend && npm run build
up:         ## full Docker stack
	docker compose up -d --build
down:
	docker compose down
demo:       ## static read-only demo build into frontend/out (what GitHub Pages serves)
	cd frontend && JOBBR_STATIC=1 NEXT_PUBLIC_DEMO=1 npm run build
