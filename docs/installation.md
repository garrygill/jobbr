# Installation and deployment

## Requirements

| | Minimum | Comfortable |
| --- | --- | --- |
| No local model (built-in rule engine) | 2 CPU, 2 GB RAM | — |
| Small model (`qwen3:4b`, `bge-m3`) | 4 CPU, 8 GB RAM | 16 GB RAM |
| Recommended (`qwen3:8b`) | 16 GB RAM, CPU only works | 8 GB+ GPU |
| Disk | 2 GB + models (1–10 GB each) | |

## Local (SQLite)

```bash
cd backend
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/playwright install chromium          # browser for the agent
.venv/bin/python -m jobbr.main                 # API + worker + scheduler on 127.0.0.1:8000

cd ../frontend
npm ci && npm run dev                          # http://localhost:3000
```

Data lives in `backend/data/` (database, generated documents, screenshots, encryption key). Back up that folder.
Optional extras: `pip install -e ".[docling]"` for layout-aware PDF parsing, `".[st]"` for Sentence Transformers
embeddings without Ollama.

## Docker Compose

```bash
cp .env.example .env        # optional
docker compose up -d --build
```

Services: `db` (PostgreSQL 17 + pgvector), `redis`, `ollama`, `api`, `worker`, `web`. Only `web` publishes a port
(3000). GPU: add `-f docker-compose.gpu.yml`. Pull models from the **AI Models** page or
`docker compose exec ollama ollama pull qwen3:8b`.

Behind HTTPS, set `JOBBR_PUBLIC_URL=https://your.host` and `JOBBR_COOKIE_SECURE=true`.

## Database migrations

Alembic runs automatically at API start (`JOBBR_RUN_MIGRATIONS=true`). Manually:

```bash
cd backend && .venv/bin/alembic upgrade head
```

On PostgreSQL the first migration enables the `vector` extension.

## Model setup wizard

Onboarding step 4 and the **AI Models** page detect RAM, CPU and GPU, recommend a tier, and download, switch or delete
models through Ollama. Changing the embedding model re-scores every job, because vectors from different models are not
comparable.

## Optional integrations

All are free to create and all are off until configured.

- **Gmail / Google Calendar**: create an OAuth client in Google Cloud, add the redirect URI shown on the Integrations page, set `JOBBR_GOOGLE_CLIENT_ID` / `JOBBR_GOOGLE_CLIENT_SECRET`.
- **Outlook**: register an app in Microsoft Entra, set `JOBBR_MICROSOFT_CLIENT_ID` / `JOBBR_MICROSOFT_CLIENT_SECRET`.
- **IMAP**: no server configuration; connect with an app password in the UI.
- **USAJOBS / Adzuna**: free API keys via `JOBBR_USAJOBS_*` / `JOBBR_ADZUNA_*`.

## Optional desktop packaging

Jobbr is a local web app, so the simplest desktop experience is `make api` + `make web` and a browser shortcut. To ship
a single window, wrap the two processes with [Tauri](https://tauri.app) (MIT/Apache-2.0): point the Tauri window at
`http://localhost:3000` and declare the API and `node .next/standalone/server.js` as sidecars. This is not built in
this repository.
