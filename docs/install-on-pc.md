# Install Jobbr on this PC

This file is a hand-off for Claude Code running **on your own computer**. Open a Claude Code session on the PC
(Claude desktop app → Code → run locally, or `claude` in PowerShell), attach or paste this file, and say:
**"Follow this file."**

---

## For Claude: what to do

You are installing **Jobbr**, a free, open-source, self-hosted job application assistant, on the user's Windows PC
(computer name MORPHEUS). Source: https://github.com/garrygill/jobbr (branch `main`). It was built and tested in a Linux
cloud session; it has **not yet been run on Windows or with Docker**, so expect to fix small platform issues. Fix them
in the code if needed and tell the user what you changed.

Work step by step, run the commands yourself, and check each one succeeded before moving on. Ask the user before
installing system software (Docker Desktop, Python, Node, Git, Ollama) and before anything that needs admin rights.

### 1. Check what is installed

```powershell
git --version
docker --version
docker compose version
python --version
node --version
```

Choose the path:
- **Docker Desktop installed and running** → path A (full stack, recommended).
- Otherwise → path B (no Docker; needs Python 3.11+ and Node 20+). Offer to install whatever is missing
  (e.g. `winget install Git.Git`, `winget install Python.Python.3.13`, `winget install OpenJS.NodeJS.LTS`,
  or `winget install Docker.DockerDesktop` for path A, which needs WSL 2 and a restart).

### 2. Get the code

Pick a normal folder (not inside a hidden folder), e.g. `%USERPROFILE%\Documents`:

```powershell
cd $env:USERPROFILE\Documents
git clone https://github.com/garrygill/jobbr
cd jobbr
```

If the folder already exists, `git pull` instead.

### 3A. Docker path

```powershell
docker compose up -d --build
docker compose ps
```

First build takes 10–20 minutes. All services (`db`, `redis`, `ollama`, `api`, `worker`, `web`) should be running.
If `api` restarts, read `docker compose logs api`. NVIDIA GPU (needs NVIDIA drivers + WSL 2):
`docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d`.

Known things to watch for:
- `env_file` with `required: false` needs Docker Compose 2.24+. If Compose is older, remove the `env_file` lines
  from `docker-compose.yml` or create an empty `.env`.
- The `frontend` image runs `npm ci`, so `frontend/package-lock.json` must be present (it is in the repo).

### 3B. No-Docker path

API (first PowerShell window):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -e .
.venv\Scripts\playwright install chromium
.venv\Scripts\python -m jobbr.main
```

It should print `Uvicorn running on http://127.0.0.1:8000`. Data is stored in `backend\data`.

Web app (second PowerShell window):

```powershell
cd frontend
npm ci
npm run dev
```

Optional local AI: install Ollama (`winget install Ollama.Ollama`), then `ollama pull qwen3:8b` and
`ollama pull bge-m3` (pick `qwen3:4b` if the PC has under 16 GB RAM). Jobbr works without it using its built-in engine.

The `Makefile` uses Linux paths (`.venv/bin`), so don't use `make` on Windows; use the commands above.

### 4. Check it works

- Open http://localhost:3000 in the browser.
- `http://localhost:3000/api/status` should return JSON with `"has_users": false` on a fresh install.
- The user creates their account and goes through the 5 setup steps themselves (their résumé and details stay on
  this PC). Don't create an account for them or fill in their personal information.

### 5. Tell the user

- How to open it: http://localhost:3000
- How to stop and start it (Docker: `docker compose down` / `docker compose up -d`; no-Docker: close the two windows /
  re-run the two start commands).
- How to update later: `git pull`, then Docker `docker compose up -d --build`, or no-Docker
  `.venv\Scripts\pip install -e .` in `backend` and `npm ci` in `frontend`, then restart.
- Anything you had to change to make it run on Windows. If you changed code, offer to commit it on a new branch.

### Ground rules (from the project)

- Never fabricate qualifications, experience or skills, and never guess answers to sensitive questions
  (work authorization, criminal history, disability, legal declarations) on the user's behalf.
- Don't send email, create calendar events or submit job applications during setup.
- Keep the user's personal details and documents on this PC.
