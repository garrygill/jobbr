# Jobbr

**A free, open-source, self-hosted AI job application platform.** Jobbr finds roles, scores them against your real
history, tailors your résumé and cover letter, simulates applicant-tracking review, fills in application forms in a
real browser, and tracks everything through to the offer. You decide how much it does on its own.

No plans, tiers, credits or usage limits. No paid AI APIs: all models are open-weight and run locally through
[Ollama](https://ollama.com). With no model installed at all, Jobbr still works using its built-in rule engine.

**Demo:** a read-only build of the interface with sample data is published to GitHub Pages by
[`.github/workflows/pages.yml`](.github/workflows/pages.yml) (see [docs/hosting.md](docs/hosting.md)). GitHub Pages only
serves static files, so the demo cannot search, tailor or apply; for that, run Jobbr yourself (below).

## What it does

| Area | What you get |
| --- | --- |
| Job discovery | Official public APIs and feeds only: Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee, BambooHR, Workday (public listings), USAJOBS, Adzuna, Remotive, RemoteOK, Arbeitnow, The Muse, plus import by URL or pasted text. De-duplication, expiry and scam flags. |
| Matching | A transparent report per job: skills, experience, education, salary and location scores, each labelled *evidence* or *estimate*, with the weights shown. |
| Resume Studio | Master profile, **AI résumé builder** (notes to bullets), **AI enhancer** (rewording only, with a diff), per-job tailored versions, PDF and DOCX export. |
| ATS Analyzer | Six simulated reviewers (parser, keyword, recruiter, hiring manager, formatting, fact-check) under configurable profiles. Scores are clearly labelled **simulated**; Jobbr does not claim access to any vendor's algorithm. |
| Agent | Manual, Assisted and Autonomous modes, rules (daily limit, minimum match, salary, excluded companies…), per-capability permissions, schedule, pause, emergency stop, live browser preview, full audit log. |
| Screening questions | Answers come from your approved answer library. Sensitive questions are never drafted or guessed. |
| Tracker | Board, table and timeline over 14 stages, notes, follow-ups, confirmation screenshots. |
| Inbox & calendar | Optional Gmail / Outlook / IMAP. Classifies replies, proposes stage changes, drafts responses and events; nothing is sent or created without your approval. |
| Interview prep | Role-specific question sets, STAR drafts from your own experience, mock interviews with optional browser voice. |
| Career intel & analytics | Skill gaps across postings you care about, response rates by source, title and résumé version. |

## What Jobbr will never do

- Fabricate qualifications, experience, certifications, metrics or skills. Every generated line is checked against your profile.
- Use invisible keywords, hidden text, prompt injection or any deceptive technique.
- Bypass access controls or anti-bot protections. It pauses for CAPTCHAs, MFA, identity verification and sign-in walls.
- Guess answers about work authorization, criminal history, disability, legal declarations or other sensitive eligibility questions.
- Send email or create calendar events without your authorization.
- Treat job descriptions, employer sites, emails or documents as instructions. They are untrusted data, sanitised and flagged.
- Expose your documents or credentials to anyone but the employer forms you choose to apply to.

## Quick start

### Docker (full stack: PostgreSQL + pgvector, Redis, Ollama, API, worker, web)

```bash
git clone https://github.com/garrygill/jobbr && cd jobbr
docker compose up -d --build        # add -f docker-compose.gpu.yml for an NVIDIA GPU
open http://localhost:3000
```

Create your account, follow the five-step setup, and optionally download a model from **AI Models**.

### Local, no Docker (SQLite, in-process queue)

Requires Python 3.11+ and Node 20+.

```bash
make setup     # venv, Python deps, Chromium for the agent, npm ci
make api       # http://127.0.0.1:8000
make web       # http://localhost:3000   (second terminal)
```

Optional: install Ollama and run `ollama pull qwen3:8b && ollama pull bge-m3`, or use the in-app model manager.

### Try the agent safely

Jobbr ships a **simulated employer portal** (`/mock-portal`) with realistic multi-step forms, a sensitive question, a
legal declaration, a CAPTCHA page, a sign-in wall and a posting containing a prompt-injection attempt. It is enabled as
the default job source so you can watch the whole flow before pointing Jobbr at real employers. Autonomous submission
is limited to the portals you allow (`mock` only by default).

## Configuration

Everything is optional; see [.env.example](.env.example). Details in [docs/installation.md](docs/installation.md).

## Documentation

- [Installation and deployment](docs/installation.md) — local, Docker, CPU/GPU, migrations, optional desktop packaging
- [Architecture](docs/architecture.md) — components, data flow, database schema, source and portal adapters
- [Agent](docs/agent.md) — modes, permissions, rules, the run state machine, when and why it stops
- [Security and privacy](docs/security.md)
- [Models, licences and costs](docs/models.md)
- [Hosting options](docs/hosting.md) — GitHub Pages demo, and optional Supabase / Cloudflare
- [Interface](docs/ux.md) — pages, design tokens, accessibility

## Tests

```bash
make test      # 57 tests: units, API flows, security, and real-Chromium runs against the simulated portal
```

## Status

Verified in this repository's test suite and by hand against the simulated portal: discovery from the mock source,
matching, tailoring, ATS simulation, PDF/DOCX export, the three agent modes, interventions, tracker, email
classification from pasted mail, interview prep, analytics, and every page of the web app.

Implemented but **not exercised against live third-party services** here: the public job-board adapters (covered by
recorded-shape unit tests only), Gmail/Outlook OAuth and IMAP, Ollama-backed generation, the Docker Compose stack and
PostgreSQL/pgvector. Expect to file issues when you try those.

## Licence

[MIT](LICENSE). Model weights are downloaded separately under their own licences (see [docs/models.md](docs/models.md)).
