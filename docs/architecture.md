# Architecture

```
Browser ── Next.js web (port 3000) ──/api proxy──► FastAPI (port 8000) ──► PostgreSQL + pgvector  (or SQLite)
                                                     │  ▲                    Redis queue           (or in-process)
                                                     │  └── worker + scheduler (same code, `python -m jobbr.queue`)
                                                     ├──► Ollama (local open models)               (or rule engine)
                                                     └──► Playwright Chromium ──► employer application forms
```

The browser only ever talks to the web origin. The API holds the session cookie (HttpOnly, SameSite=Lax).

## Backend layout (`backend/jobbr`)

| Module | Responsibility |
| --- | --- |
| `api/core.py`, `api/ops.py` | REST API: auth, profile, jobs, résumés, ATS, letters, answers; applications, agent, audit, email, calendar, integrations, interviews, career, analytics, models |
| `discovery/` | Source adapters and the sync engine (rate limiting, de-duplication, expiry, scam flags) |
| `matching.py` | Requirement extraction and the transparent match report |
| `resume/` | Parser, builder, enhancer, tailoring, simulated review panel, PDF/DOCX rendering |
| `screening.py` | Question classification and the approved-answer engine |
| `agent/rules.py` | Modes, permissions, rule evaluation, authorization, schedule |
| `agent/orchestrator.py` | LangGraph run graph, interventions, resume-after-human |
| `agent/browser.py` | Playwright form engine and portal adapters |
| `mail/` | Gmail, Outlook, IMAP providers; classification; drafts; calendar |
| `ai/` | Ollama client, embeddings, model catalogue, text utilities |
| `security.py`, `privacy.py` | Untrusted-content sanitising, encryption, redaction; export, retention, deletion |
| `mockportal.py` | Simulated employer career site for safe end-to-end runs |
| `queue.py` | Task queue (Redis or in-process), worker loop, scheduler |

## Deterministic core, optional model

Parsing, matching, tailoring selection, ATS simulation and form filling are deterministic code. A local model, when
present, only improves free text (summaries, bullets, letters, answers), and its output is fact-checked against the
master profile before it is kept: unknown employers, titles, numbers, skills and credentials are rejected.

## Database schema

`users`, `sessions`, `profiles` (master profile + preferences + embedding), `source_configs`, `jobs` (posting, parsed
requirements, match report, flags, embedding), `resumes` (versioned, per job), `cover_letters`, `applications`,
`application_events`, `answers` (approved answer library), `agent_settings`, `agent_runs`, `agent_steps`,
`interventions`, `audit_log`, `integrations` (encrypted credentials), `emails`, `email_drafts`, `calendar_events`,
`interview_preps`, `mock_interviews`, `ai_settings`, `tasks`.

Every row is owned by a user and every query filters on it. Embeddings use `pgvector` on PostgreSQL and JSON arrays
with in-process cosine similarity on SQLite.

## Job source adapters

Each adapter in `discovery/sources.py` is a function from a config (company slug, query) to normalised postings, using
the provider's documented public API or feed. No scraping behind logins and no evasion; requests are identified by a
`jobbr/…` user agent and spaced per host (`JOBBR_SOURCE_MIN_INTERVAL_S`). Adding a source is one function plus a
registry entry.

## Portal adapters

`agent/browser.py` has one generic form engine (label-driven field classification, multi-step navigation, uploads,
validation reading) and thin per-portal hints: `mock`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`, `workable`,
`bamboohr`, and `workday` / `icims` / `taleo` (account-wall portals, where the agent stops and hands over). Unknown
sites use the `generic` adapter and are never submitted autonomously unless you add them to `allowed_portals`.

## Frontend (`frontend/src`)

Next.js 15 app router, React 19, TypeScript, Tailwind, SWR. `lib/api.ts` is the only place that talks to the API.
`components/ui.tsx` holds the design-system primitives; pages live under `app/(app)/`.
